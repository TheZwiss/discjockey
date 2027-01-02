"""Pure functions: state, run reports, settings and the preview plan -> the JSON of each hub screen (spec "hub" 6.9).

No file access and no clock here: the API passes everything in (today, now, and helpers that turn a track into a
cover or audio URL). Every number on the screens comes from these functions.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Callable, NamedTuple
from urllib.parse import quote_plus

from .. import batches, cdj as cdj_rule, missing as missing_rule, playlists_file as pf, trash as trash_rule, words
from ..accounts import (ACCOUNTS, BROWSERS, DEFAULT_LIMITS, MAX_LIMIT, PREMIUM_MIN_KBPS, SERVICES, SERVICE_NAMES,
                        SERVICE_SIGNALS)
from ..accounts import (ZONE_TONES, assessment as service_assessment, zone_index, zones as service_zones)
from ..names import expected_stem, fold, search_fold
from ..models import (CONTAINER_NAMES, FORMAT_NAMES, OWN_FILE, SERVICE_NAMES as PLAYLIST_SERVICES, SOURCE_NAMES,
                      Action, AiffBatchRow, BatchResult, BatchRow, DupFile, DuplicateGroup, ImportCounts, MoveRow, PlannedMove,
                      PlaylistRecord, Question, WatchedFolder, file_missing, is_own, rev as record_rev, split_token, track_link as key_link)
from ..pacing import KEEP_SIGNALS, LIMIT_WAITS, PAUSED_WAITS, Budget, streak_stopped
from ..planner import KIND_RANK, WAIT_DAYS, TidyRow, never_tokens, out_of_place, replacement_dir, tidy_rows
from ..quality import quality_line
from ..report import (CRASH_MESSAGE, DONE_SECTIONS, LEFT_OUT, NEW_SINCE_PREVIEW, PART_LABELS, PLAN_LABELS,
                      PROBLEM_SECTIONS, QUIET_SECTIONS, SECTIONS, SYNC, UNHANDLED_SECTIONS, auto_upgrade_line, check_text,
                      result_folder)
from ..settings import MAX_EXTRA, SCOPE_KINDS, Settings
from ..words import (ASKED_NO_FILE_TEXT, ASKED_WAIT_TIP, AUTO_BATCH_DETAIL, BATCH_CLEAN_NAME, BATCH_MADE_AIFF,
                     BATCH_PLACED, CHECK_CHOICE, CHECK_NEXT_SYNC,
                     CHECK_NOTHING_DELETED, CHECK_NO_DOWNLOADS, CHECK_UNDO, CHROMIUM, CLOSE_LABEL,
                     CLOSE_TITLE, GAIN_KBPS, LIBRARY_FILTER_LABELS, NO_CHANGE_HEADLINE, NO_PLAYLIST_USES_IT, NOTHING_TO_UNDO, OTHER_FILES_BODY, OTHER_FILES_LABEL,
                     OTHER_FILES_TITLE, PACE, PLAN, PLAYLIST_NOT_READ, PLAYLIST_OFF_LINE, PLAYLIST_REMOVE_LABEL, PLAYLIST_REMOVE_TITLE,
                     REMOVAL_LABEL, REOPEN_TITLE, SERVICE_TITLES, SIGN_OUT_BODY, SIGN_OUT_LABEL, SPOTIFY_STATE,
                     SPOTIFY_STATE_NO_NAME, SWITCHED_OFF_DIM, SWITCH_OFF_HEADLINE, TIDY_EMPTY, TIDY_NO_PLAYLISTS, TODO_EMPTY, TODO_GROUP_EMPTY,
                     TOOLS_BACK_BODY, TOOLS_BACK_LABEL, TOOLS_FIX_TEXT, UNKNOWN_HEADLINE, account_compact, account_row, account_sub,
                     account_title, add_headline, also_text, away_tag, backlog_line, backlog_unit, bought_target, browser_label,
                     card_status_text,
                     check_downloads, checked_line, checklist_text, clears_text, count as count_words, cutoff_label,
                     cutoff_text as cutoff_phrase, crate_tip, crates_too_many, crates_too_many_note, day_label, day_tooltip, day_unit, days_count,
                     days_to_load_text, downloaded_of, downloads_count, estimate_text, extra_label, file_state_text, files_count,
                     folder_check_line, folder_count, folder_tip,
                     folder_label, folder_state, folders_with_music, folders_change, folders_row_line, gain_caption, gain_line, gain_without_share,
                     health_line, import_done, import_phase, import_share, import_stopped, in_place, in_todo_text, in_todo_tip, instead_of, keychain_hint,
                     ladder_chip_label, ladder_line, ladder_rung_text, last_download, library_empty_body, library_empty_text,
                     library_folder_tip,
                     library_place, liked_music_sub,
                     limit_suggestion, limits_signal, login_choice_label, login_choice_note, login_offer_hint, login_offer_text,
                     minutes_estimate, music_close_body, names_text, next_try_text, no_file_text, overlap_hint, overlap_text, overlap_unit, person_steps,
                     playlist_found_line,
                     playlist_info_line, playlist_lossless, playlist_owner, playlist_read_line, playlist_remove_body,
                     playlist_setup_line, playlist_tip, playlist_track_note, playlists_count, plural, problem_words, qobuz_share_text, quality_split, quality_text, removal_body, removal_title,
                     read_blocked_text, remove_row_text, rename_headline, reopen_text, reroute_headline, row_dim_text, run_when,
                     took_text,
                     upgrades_ready,
                     save_headline, settings_row_line,
                     setup_step_blocked, short_path, short_url, source_how_text, sign_in_hint, sign_in_phase, sign_out_title,
                     signal_latest, signal_title, spotify_note, spotify_row, spotify_title, tidy_count, today_line,
                     tidy_only_yours, todo_signal, tracks_count, tool_line, tool_purpose, tool_value, tools_back_text, tools_back_title, tracks_move,
                     undo_confirm, undo_going,
                     undo_row_name, unknown_text, unreadable_label, unreadable_where, update_about, update_link,
                     update_panel, verdict_sub, verdict_title, wait_text, wait_tip, watched_text, watched_tip, zone_range)
from ..sources import SOURCES
from ..rekordbox import eligible
from .ids import fmt as fmt_id
from ..rekordbox.master import Status as RekordboxStatus
from ..library import undo_chain
from ..upgrades import LOSSLESS_VERSION, can_undo, swap_possible, upgrade_name

SECONDS_PER_DOWNLOAD = 70  # average per acquisition or upgrade check: pause, download, conversion, long breaks
WEAK_HZ = 17_000  # a lossy cutoff at or below this is audible: "weak"
QUALITIES = ("lossless", "good_lossy", "weak", "fake", "missing")
SIGNAL_DAYS = 14
LOSSLESS_SECTIONS = ("new_lossless", "redownloaded", "bought", "replaced", "swapped", "added_new", "upgraded",
                     "placed_missing")
LOSSY_SECTIONS = ("new_not_lossless", "fake")
MOVED_SECTIONS = ("moved", "adopted")
NEW_FILE_SECTIONS = ("new_lossless", "new_not_lossless", "fake", "redownloaded", "bought", "replaced", "added_new")
UPGRADED_SECTIONS = ("swapped", "upgraded", "placed_missing")  # a song the library had got a better version
CHECKED_STATUSES = ("lossless", "not_lossless", "fake_lossless")  # what the sound check says of a file a run made
# the filter of a run's live list a quality falls under (`result_badge`)
QUALITY_CHIPS = {"lossless": "lossless", "good_lossy": "lossy", "weak": "lossy", "fake": "lossy"}
# the sections whose line has a file to picture: what got something done, a fake lossless download, a found better
# version, and `adopted` (past runs only)
FILE_SECTIONS = DONE_SECTIONS | {"fake", "upgrade_ready", "adopted"}
STOPPED_NOTE = "stopped before this track was done"
LAST_RUNS = 30  # on the dashboard; the panel scrolls, "All runs" has the whole history by month


# --- quality of one entry ---

def quality_class(e: dict) -> str:
    """The colour of a track: lossless (green), good_lossy (yellow), weak (red), fake (purple), missing (red)."""
    status = e.get("status")
    if status == "lossless":
        return "lossless"
    if status == "fake_lossless":
        return "fake"
    if status == "missing":
        return "missing"
    cutoff = e.get("cutoff_hz")
    return "weak" if cutoff and cutoff <= WEAK_HZ else "good_lossy"


def _khz_number(hz: int | None) -> str | None:
    """A frequency in kHz with one decimal, without the unit ("16.0"); None when unknown."""
    return f"{hz / 1000:.1f}" if hz else None


def khz(hz: int | None) -> str | None:
    number = _khz_number(hz)
    return f"{number} kHz" if number else None


def quality_label(e: dict) -> str:
    q = quality_class(e)
    if q == "lossless":
        return "LOSSLESS"
    if q == "missing":
        return "NOT FOUND"
    if q == "fake":
        return f"FAKE · {khz(e.get('cutoff_hz'))}" if e.get("cutoff_hz") else "FAKE"
    return khz(e.get("cutoff_hz")) or "LOSSY"


def _checked(result: Mapping) -> dict | None:
    """The sound check a result speaks of, as `quality_class` reads it; None when the result stored no status (a
    report of an earlier version may not have)."""
    status = result.get("status")
    return {"status": status, "cutoff_hz": result.get("cutoff_hz")} if status in CHECKED_STATUSES else None


def result_badge(result: Mapping) -> dict:
    """A finished song's badge, its words, the filter it falls under and the file its picture is of, from its result (a
    `Result` as a dict, also one from a report of any earlier version): the one place that turns a result into a
    quality. A line that speaks of no sound check (dropped, moved, …) has no quality, and no filter but "All"."""
    section, error_kind = result.get("section") or "", result.get("error_kind")
    quality = label = None
    if section == "upgrade_ready":  # the found file's quality; `status` is still the current file's
        # a report from before `found_status`: a Qobuz find is lossless, any other is the lossy stream
        found = result.get("found_status") or ("lossless" if result.get("source") == "qobuz" else "not_lossless")
        quality = quality_class({"status": found})
    elif section in PROBLEM_SECTIONS:
        quality = "missing"
    elif section != "moved" and (checked := _checked(result)):
        quality, label = quality_class(checked), quality_label(checked)
    picture = None
    if result.get("track_id") and section in FILE_SECTIONS:
        picture = "upgrade" if section == "upgrade_ready" else "current"
    chip = "problems" if section in PROBLEM_SECTIONS else QUALITY_CHIPS.get(quality)
    text = words.result_badge_text(section, label, error_kind, result.get("folder") or "")
    source = result.get("source")
    source_name = words.SHORT_SOURCE.get(source, source) if source else None
    return {"tone": quality or ("other" if section == "moved" else "muted"), "quality": quality, "text": text,
            "row_text": words.result_row_text(text, chip, source_name, error_kind), "chip": chip,
            "line_text": words.result_line_text(section, quality, error_kind), "picture": picture}


def add_result(before: Mapping | None, chip: str | None) -> dict:
    """The counts of a run's results so far (the shape `ResultCounts`) with one more of filter `chip` (`ResultBadge`'s)
    than `before` has; without `before`, of that result alone."""
    counts = dict(before) if before else {"all": 0, "lossless": 0, "lossy": 0, "problems": 0}
    counts["all"] += 1
    if chip:
        counts[chip] += 1
    return counts


def sound_checked(e: dict) -> bool:
    """False while an imported file has only the codec's provisional quality (import_state "identified": tags read,
    sound not judged yet, plan library stage 4 D1). Every count of qualities leaves such a file out."""
    return e.get("import_state") != "identified"


def quality_counts(entries: list[dict]) -> dict:
    """How many entries are of each quality; files whose sound isn't checked yet are not counted."""
    by = {q: 0 for q in QUALITIES}
    for e in entries:
        if sound_checked(e):
            by[quality_class(e)] += 1
    return by


def _not_lossless(by: Mapping[str, int]) -> int:
    """How many of the counted files (`quality_counts`) are not lossless."""
    return by["good_lossy"] + by["weak"] + by["fake"]


# --- formulas (spec 6.9) ---

def share_of(by: Mapping[str, int]) -> float | None:
    """The share of the counted files (`quality_counts`) that are lossless, to four places; None when none is counted.
    Rounding never makes it none or all while it isn't (`words.percent_text` says "100 %" only of all)."""
    counted = sum(by.values())
    if not counted:
        return None
    share = round(by["lossless"] / counted, 4)
    return min(max(share, 0.0001), 0.9999) if 0 < by["lossless"] < counted else share


def lossless_share(state: dict) -> dict:
    """The Dashboard's lossless tile (`DashboardLossless`): the lossless songs among those in playlists (hidden ones
    count; a file whose sound isn't checked yet doesn't), with the line under the share and the bar in words."""
    songs = [e for e in state["tracks"].values() if e.get("in_playlists")]
    by = quality_counts(songs)
    checked = sum(by.values())
    return {"share": share_of(by), "lossless": by["lossless"], "total": checked, "by_quality": by,
            "share_text": health_line(by["lossless"], checked, len(songs), by["missing"]),
            "by_quality_text": quality_split(by, 0)}


def run_minutes(downloads: int) -> int:
    """≈ 70 s per acquisition or upgrade check (a bought file counts as 0), rounded to 5 minutes (at least 5)."""
    if downloads <= 0:
        return 0
    return max(5, 5 * round(downloads * SECONDS_PER_DOWNLOAD / 300))


def minutes_by_downloads(most: int) -> list[int]:
    """run_minutes for 0 .. `most` downloads. The Sync page ticks and unticks actions, so it needs the time for any
    smaller count at once; it looks it up here instead of repeating the formula (and without a bridge call per tick)."""
    return [run_minutes(n) for n in range(max(most, 0) + 1)]


def days_to_load(rest: int, remaining_today: int, limit: int) -> int:
    """The days the rest takes, today counted only when something is left today: 1 if the rest fits today's
    remaining allowance, else 1 + ceil((rest − today's remaining) ÷ daily limit); with nothing left today it starts
    tomorrow: ceil(rest ÷ daily limit). 0 when nothing is left to load. The window's twin: lib/days.ts."""
    if rest <= 0:
        return 0
    remaining_today = max(0, remaining_today)
    if rest <= remaining_today:
        return 1
    return (1 if remaining_today else 0) + math.ceil((rest - remaining_today) / limit)


def assessment(limit: int, service: str = "qobuz") -> dict:
    """A guess, labelled as one (accounts.assessment: the zone that holds the limit), with the zone's colour and the
    verdict's words."""
    out = service_assessment(service, limit)
    return {**out, "tone": ZONE_TONES[out["level"] - 1], "title_text": verdict_title(out["level"]),
            "sub_text": verdict_sub(out["level"])}


def services_of(settings: Settings) -> list[str]:
    """The services with a daily limit that are set up, in quality order. Qobuz counts as set up unless the user said
    "I don't have Qobuz" (a missing login shows up when a sync starts, as before)."""
    return ([] if settings.qobuz_skipped else ["qobuz"]) + [s for s in ACCOUNTS if s in settings.download_accounts]


def budget(state: dict, settings: Settings, today: date, service: str = "qobuz") -> dict:
    b = Budget(state, lambda: None, settings, today=lambda: today, service=service)
    return {"used": b.used_today(), "allowance": b.allowance(), "limit": b.limit(),
            "carry_over": b.carry_over(), "extra": settings.extra_of(service, today), "remaining": b.remaining()}


def moneys(state: dict, settings: Settings, today: date) -> dict[str, dict]:
    return {s: budget(state, settings, today, s) for s in services_of(settings)}


def counting(money: dict[str, dict]) -> dict[str, dict]:
    """The accounts of `money` a planned download counts against (plan "Decisions" 2): Qobuz alone when it is set up (a
    track waits when Qobuz is used up, as before), else all of them. Empty: no limit at all (only the free sources)."""
    return {"qobuz": money["qobuz"]} if "qobuz" in money else money


def gate(money: dict[str, dict]) -> dict | None:
    """What is left and the daily limit of the accounts that count (`counting`), together; None without a limit."""
    counted = counting(money)
    if not counted:
        return None
    return {key: sum(m[key] for m in counted.values()) for key in ("remaining", "limit")}


def day_limit(money: dict[str, dict]) -> dict | None:
    """Today as one whole, for the day's bar; `money`: `moneys()`. Of the accounts that count (`counting`): what they
    used today, the day's sum, `used` and what is left (so a limit lowered below today's use fills the bar and leaves
    nothing, never less), and each one's name and what its allowance is made of. None without a daily limit."""
    counted = counting(money)
    if not counted:
        return None
    used = sum(m["used"] for m in counted.values())
    accounts = [{"name": SERVICE_NAMES[s], **{k: m[k] for k in ("limit", "carry_over", "extra")}}
                for s, m in counted.items()]
    return {"accounts": accounts, "used": used, "allowance": used + sum(m["remaining"] for m in counted.values())}


def split(needed: int, money: dict[str, dict]) -> list[dict]:
    """Which service the planned downloads are expected to use (spec §7). With Qobuz set up, Qobuz takes them up to
    what's left and the accounts only get the tracks Qobuz doesn't have, so they show what's left, not a share.
    Without Qobuz, the accounts fill up in order. Both are estimates ("about"), except Qobuz's own number."""
    out, rest, counted = [], needed, counting(money)
    for service, m in money.items():
        behind = service not in counted
        uses = None if behind else min(rest, m["remaining"])
        out.append({"service": service, "name": SERVICE_NAMES[service], "uses": uses, "left": m["remaining"],
                    "limit": m["limit"], "about": service != "qobuz"})
        rest -= uses or 0
    return out


def plan_counts(actions: list) -> dict:
    c = {"new": 0, "retries": 0, "redownloads": 0, "bought": 0, "weekly_checks": 0}
    for a in actions:
        if a.kind == "acquire":
            c[{"new": "new", "retry": "retries", "redownload": "redownloads"}.get(a.reason, "new")] += 1
        elif a.kind == "adopt_bought":
            c["bought"] += 1
        elif a.kind == "upgrade":
            c["weekly_checks"] += 1
    return c


DOWNLOAD_KINDS = ("acquire", "upgrade")  # the actions that take time and count against a daily limit


def downloads_in(actions: list) -> int:
    return sum(1 for a in actions if a.kind in DOWNLOAD_KINDS)


def estimate(actions: list, money: dict | None, accounts: list | tuple = ()) -> dict:
    """Once today's allowance is used up, the rest is queued for the next run at once, so only the downloads that fit
    today take time. `money`: gate(); None means no limit. The qobuz_* names stay for one release (spec §8)."""
    needed = downloads_in(actions)
    left = None if money is None else money["remaining"]
    limit = 0 if money is None else money["limit"]
    fits = needed if left is None else min(needed, left)
    return {"duration_min": run_minutes(fits), "qobuz_limit": limit, "qobuz_needed": needed,
            "qobuz_left": needed if left is None else left, "qobuz_uses": fits,
            "accounts": list(accounts), "left": left, "limit": limit}


def sync_estimate(actions: list, money: dict[str, dict]) -> dict:
    """The preview's estimate: `estimate()` plus what the page needs for any ticked subset of the plan. A subset has
    fewer downloads, and at most `left` of them run, so `qobuz_uses` is the most it can run today. `minutes_by_downloads`
    is the time for 0 .. that many downloads. Each account also gets `uses_by_downloads`: its `uses` (split()) for
    each of those counts, null for an account behind Qobuz; a larger count runs no more, so the page takes the last
    entry. The page looks these up and never repeats split() or the formula. `money`: moneys()."""
    needed = downloads_in(actions)
    e = estimate(actions, gate(money), split(needed, money))
    most = e["qobuz_uses"]
    by_count = [split(n, money) for n in range(most + 1)]
    accounts = [{**acc, "uses_by_downloads": None if acc["uses"] is None else [rows[i]["uses"] for rows in by_count]}
                for i, acc in enumerate(e["accounts"])]
    return {**e, "accounts": accounts, "minutes_by_downloads": minutes_by_downloads(most)}


def planned(prep, state: dict) -> tuple[list, list]:
    """The preview's actions split by the current "never download" list: (to do, never download). A track marked or
    unmarked after the read moves at once, without reading Spotify again."""
    if prep is None:
        return [], []
    never = state.get("never") or {}
    both = sorted([*prep.plan.actions, *prep.plan.never], key=lambda a: (KIND_RANK[a.kind], a.order))
    out: tuple[list, list] = ([], [])
    for a in both:
        out[a.kind == "acquire" and a.track_id in never].append(a)
    return out


def still_to_load(prep, money: dict | None, state: dict) -> dict:
    """Acquisitions in the latest preview plan, and how many days they take at the current limits (money: gate())."""
    count = sum(1 for a in planned(prep, state)[0] if a.kind == "acquire") if prep else None
    if count is None:
        return {"count": None, "days": None, "fits_today": None}
    days = (1 if count else 0) if money is None else days_to_load(count, money["remaining"], money["limit"])
    return {"count": count, "days": days, "fits_today": money is None or count <= money["remaining"]}


@dataclass(frozen=True)
class ReadView:
    """What the pages show of the stored read, as `HubApi._read_view` gathers it (this module does no I/O): `prep` the
    plan derived from it (None before the first good read), `read_at` when it was stored, `problem` / `problem_service` /
    `message` the newest sync read's (a failed first read shows its problem with no plan), `read_id` its name
    (`read:<n>`, None before the first good read), `auto_read` the window's one automatic read of this session has
    started, `lines_changed` playlists.txt's lines are not those the read was made for, `no_active_playlist` there is
    no playlists.txt, or none of its lines is switched on."""
    prep: object | None = None
    read_at: datetime | None = None
    problem: str | None = None
    problem_service: str | None = None
    message: str = ""
    read_id: str | None = None
    auto_read: bool = False
    lines_changed: bool = False
    no_active_playlist: bool = False


def read_words(problem: str | None, problem_service: str | None, message: str, services: Sequence[Mapping],
               no_active_playlist: bool, lines: Sequence[Sequence[str]] = ()) -> dict:
    """What the read status says: `said`, the last read's problem in words; `login_block`, the playlist service that
    has to be connected (or connected again) before a read (an expired login is the read's own finding, so its message
    stands under the headline as in `said`), and `login_block_text`, which playlists wait for that login;
    `blocked` and `blocked_text`, that Read playlists can't run and why. A running sync is no part of it: no answer
    comes when one starts. `services`: the answer's rows (`service`, `connected`); `lines`: the switched-on lines of
    playlists.txt as (folder, service), in the file's order.

    A login is needed, in this order, when the read found one expired (Spotify when it names no service), when a
    service playlists.txt uses isn't connected, or when the read found one missing for a service that list doesn't
    hold (it holds only connected ones by then, and a connected one was logged in since). A read's `not_set_up` without
    a service is a playlists.txt with no playlist switched on: once one is, the read may run."""
    block = None
    off = next((s["service"] for s in services if not s["connected"]), None)
    if problem == "login_expired":
        block = ("login_expired", problem_service or "spotify")
    elif off:
        block = ("not_set_up", off)
    elif problem == "not_set_up" and problem_service and problem_service not in {s["service"] for s in services}:
        block = ("not_set_up", problem_service)
    needs_setup = problem == "not_set_up" and not problem_service and no_active_playlist
    blocked_text = read_blocked_text(block[1] if block else None, needs_setup)
    login_block = held = None
    if block:
        kind, service = block
        login_block = {**problem_words(kind, message if kind == "login_expired" else None, service),
                       "kind": kind, "service": service}
        held = words.login_block_line(kind, service, [folder for folder, named in lines if named == service])
    return {"said": problem_words(problem, message, problem_service) if problem else None,
            "login_block": login_block,
            "login_block_text": held,
            "blocked": blocked_text is not None, "blocked_text": blocked_text}


def read_status(read: ReadView, now: datetime, reading: bool, logins: Sequence[tuple[str, bool]],
                lines: Sequence[pf.Row] = ()) -> dict:
    """"Playlists read 2 min ago · ↻" (the wire field is `read_status`). problem: the last read's problem kind
    (offline: the data shown is older); problem_service: the playlist service it is about, else null. auto_read: the
    hub's one automatic read of this session has started (the Sync page then never reads by itself). lines_changed:
    playlists.txt's lines changed since the read, so the plan is from the old lines. services: each playlist service
    playlists.txt uses with whether its login is there; `logins` is (service, connected) in that order, worked out by
    the caller (this module does no I/O). `lines`: the lines of playlists.txt, switched-off ones too."""
    read_at = read.read_at
    services = [{"service": s, "name": PLAYLIST_SERVICES[s], "connected": ok} for s, ok in logins]
    return {"read_at": read_at.isoformat(timespec="seconds") if read_at else None,
            "minutes_ago": int((now - read_at).total_seconds() // 60) if read_at else None,
            "problem": read.problem, "problem_service": read.problem_service, "message": read.message,
            "lines_changed": read.lines_changed, "reading": reading, "offline": read.problem == "offline",
            "auto_read": read.auto_read,
            "services": services,
            **read_words(read.problem, read.problem_service, read.message, services, read.no_active_playlist,
                         [(r.folder, r.service) for r in lines if r.enabled])}


def auto_read_due(status: Mapping, empty: str | None, sync_running: bool) -> bool:
    """Whether the Sync page starts the session's one automatic read now: none has started, setup is done (`empty` and
    the last read's problem are not `not_set_up`), and no read and no sync of any process runs. `status`: the preview's
    read status, `empty` why the preview shows nothing."""
    return not (status["auto_read"] or status["reading"] or sync_running
                or "not_set_up" in (status["problem"], empty))


# --- run history (reports/*.json) ---

def auto_upgrade_view(block: object) -> dict | None:
    """The run's Auto-upgrade block (the report's `.json` key `auto_upgrade`, plan stage C §1.6) with the one-line
    account the end screen shows (`line`, report.auto_upgrade_line); None when the switch was off for that run (the key is
    absent) or the block is not a block."""
    if not isinstance(block, dict):
        return None
    return {**block, "line": auto_upgrade_line(block)}


def run_counts(results: Sequence[Mapping]) -> dict:
    """What a run did (the shape `RunCounts`), from its results: the one place that counts a run. `added`, `upgraded`,
    `moved`, `needs_you` and `not_found` count songs, each once however many rows it has; the three older counts
    (`lossless`, `lossy`, `problems`) count rows. `by_quality` is of the added songs, by the last file the run gave
    each; None without one, or when one stored no status."""
    added, upgraded, moved, needs, not_found = set(), set(), set(), set(), set()
    files: dict[str, Mapping] = {}  # per song, the result that last gave it a file
    lossless = lossy = problems = 0
    for r in results:
        section, status, track_id = r.get("section"), r.get("status"), r.get("track_id")
        if section in LOSSLESS_SECTIONS and status == "lossless":
            lossless += 1
        elif section in LOSSY_SECTIONS or (section in LOSSLESS_SECTIONS and status is not None):
            lossy += 1
        problems += section in PROBLEM_SECTIONS
        if not track_id:
            continue
        if section in NEW_FILE_SECTIONS:
            added.add(track_id)
            files[track_id] = r
        elif section in UPGRADED_SECTIONS:
            upgraded.add(track_id)
            files[track_id] = r
        elif section in MOVED_SECTIONS:
            moved.add(track_id)
        elif section in PROBLEM_SECTIONS:
            needs.add(track_id)
            if section == "missing":
                not_found.add(track_id)
    checked = [_checked(files[track_id]) for track_id in added]
    return {"lossless": lossless, "lossy": lossy, "problems": problems, "moved": len(moved), "added": len(added),
            "by_quality": quality_counts(checked) if checked and all(checked) else None, "upgraded": len(upgraded),
            "needs_you": len(needs), "not_found": len(not_found)}


def stopped_after(results: Sequence[Mapping]) -> int:
    """How many different songs a stopped run had done: those with a row of a section the run worked on."""
    return len({r["track_id"] for r in results
                if r.get("track_id") and r.get("section") not in UNHANDLED_SECTIONS})


# the waits a sync today would meet again: left out by the user's choice, or over a service's daily limit
NOT_TAKEN_UP = frozenset({LEFT_OUT, *LIMIT_WAITS})


def still_waiting(results: Sequence[Mapping]) -> int:
    """How many different songs the next sync takes up: those a run left `queued`, without `NOT_TAKEN_UP`'s."""
    return len({r["track_id"] for r in results
                if r.get("section") == "queued" and r.get("note") not in NOT_TAKEN_UP})


def run_state(exit_code: int | None, crashed: bool) -> str:
    """How a run ended, as its exit code and a crash tell it: the first of "crashed", "stopped", "problems" and
    "finished" that fits. Whether a finished run found nothing to do only its rows tell (`run_end`)."""
    if crashed:
        return "crashed"
    if exit_code == 130:
        return "stopped"
    if exit_code == 1:
        return "problems"
    return "finished"


def run_end(data: Mapping, after: int | None) -> dict:
    """How the run of the report `data` ended (the shape `RunEnd`); `after`: `stopped_after` of a stopped one. A
    finished run whose rows all say nothing (`report.QUIET_SECTIONS`) ended with "nothing"."""
    results = data.get("results") or []
    state = run_state(data.get("exit_code"), bool(data.get("crashed")))
    if state == "finished" and all(r.get("section") in QUIET_SECTIONS for r in results):
        state = "nothing"
    note = None
    if state == "stopped":
        note = words.stopped_text(after, still_waiting(results))
    elif state == "nothing":
        note = words.RUN_NOTHING_NOTE
    return {"state": state, "title_text": words.run_end_title(state, data.get("kind") or SYNC), "note_text": note}


def run_summary(run_id: str, data: dict, today: date) -> dict:
    results = data.get("results") or []
    started, finished = data.get("started"), data.get("finished")
    seconds = None
    if started and finished:
        span = int((datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds())
        seconds = span if span >= 0 else None  # a clock set back: how long it ran isn't known
    code = data.get("exit_code")
    after = stopped_after(results) if code == 130 else None
    return {"run_id": run_id, "id": f"report:{run_id}", "started": started, "finished": finished, "duration_s": seconds,
            "took_text": took_text(seconds), "exit_code": code, "end": run_end(data, after),
            "when_text": run_when(started, today) if started else None,
            "kind": data.get("kind") or "sync",
            "counts": run_counts(results),
            "stopped_after": after,
            "auto_upgrade": auto_upgrade_view(data.get("auto_upgrade"))}


def runs(reports: list[tuple[str, dict]], today: date) -> list[dict]:
    """Newest first. `reports`: (run id = file stem, the .json content)."""
    return [run_summary(rid, data, today) for rid, data in sorted(reports, key=lambda r: r[0], reverse=True)]


# the sections whose rows the end screen only counts
COUNTED_SECTIONS = frozenset({"checked", "queued", "skipped", "recovered"})
# the file facts a new song's row takes from the last file its run gave it, as `run_counts` counts the quality by it
FILE_FACTS = ("status", "cutoff_hz", "source", "path")


def _one_row_a_song(rows: Sequence[Mapping], stands: Callable[[Sequence[Mapping]], Mapping]) -> list[dict]:
    """`rows` with one row per song, where the first of them stood: the row `stands` picks of a song's rows, with the
    notes of all of them."""
    songs: dict[str, list[Mapping]] = {}
    for r in rows:
        songs.setdefault(r["track_id"], []).append(r)
    return [mine[0] if len(mine) == 1
            else {**stands(mine), "note": words.both_notes([r.get("note") or "" for r in mine])}
            for mine in songs.values()]


def _worst(rows: Sequence[Mapping]) -> Mapping:
    """The row that says a song's worst problem: the first of `PROBLEM_SECTIONS` it has."""
    return min(rows, key=lambda r: PROBLEM_SECTIONS.index(r["section"]))


def end_lists(results: Sequence[Mapping], auto: Mapping | None, folder_order: Sequence[str],
              there: Callable[[str], bool] = lambda path: True) -> tuple[list[dict], list[dict]]:
    """The rows of a run as the end screen shows them (the shapes `EndList`, in the screen's order, and `EndPart`, the
    rows it only counts): each row of the report is in one part. A song has one row under "Needs you" and one in the new
    files, as the counts say it once. `auto`: the run's Auto-upgrade block, which says which waiting songs were refused.
    `folder_order`: the playlist folders in playlists.txt order; `there`: whether a folder of the music folder is on the
    disk."""
    refused = {x.get("track") for x in (auto or {}).get("results") or [] if x.get("state") == "refused"}
    groups: dict[str, list] = {}
    counted: dict[str, list] = {}
    files: dict[str, Mapping] = {}  # per song, the result that last gave it a file, as `run_counts`
    for r in results:
        section, song = r.get("section") or "", r.get("track_id")
        if song and section in (*NEW_FILE_SECTIONS, *UPGRADED_SECTIONS):
            files[song] = r
        if not song or section in COUNTED_SECTIONS:
            counted.setdefault(section, []).append(r)
            continue
        if section in PROBLEM_SECTIONS:
            name = "needs_you"
        elif section in NEW_FILE_SECTIONS:
            name = "added"
        elif section == "upgraded":
            name = "upgraded"
        elif section == "upgrade_waits":
            name = "refused" if song in refused else "waiting"
        else:
            name = {"placed_missing": "placed", "rekordbox_check": "rekordbox"}.get(section, "other")
        groups.setdefault(name, []).append(r)

    def part(key: str, title: str, rows: list, count: str | None = None, path: str | None = None) -> dict:
        return {"key": key, "title_text": title, "count_text": count or words.count(len(rows)), "path": path,
                "rows": rows}

    added = []
    for r in _one_row_a_song(groups.get("added", []), lambda mine: mine[-1]):
        last = files[r["track_id"]]
        if last.get("status") and last is not r:
            r = {**r, **{fact: last.get(fact) for fact in FILE_FACTS}}
        added.append(r)
    by_folder: dict[str, list] = {}
    for r in sorted(added, key=SORTS["artist"]):
        by_folder.setdefault(r.get("folder") or "", []).append(r)
    rank = {folder: i for i, folder in enumerate(folder_order)}
    folder_parts = []
    for folder in sorted(by_folder, key=lambda f: (rank.get(f, len(rank)), fold(f), f)):
        path = f"Library/{folder}"
        folder_parts.append(part(folder, folder or words.YOUR_MUSIC, by_folder[folder],
                                 words.new_tracks(len(by_folder[folder])),
                                 path if folder and there(path) else None))

    needs = _one_row_a_song(groups.get("needs_you", []), _worst)
    parts = {
        "needs_you": [part("needs_you", words.NEEDS_YOU, needs)] if needs else [],
        "added": folder_parts,
        "auto_upgrade": [part(key, PART_LABELS[key], groups[key]) for key in PART_LABELS if key in groups],
        "placed": [part("placed", words.section_title("placed_missing"), groups["placed"])] if "placed" in groups else [],
        "other": [part("other", words.OTHER_CHANGES, groups["other"])] if "other" in groups else [],
        "rekordbox": ([part("rekordbox", words.section_title("rekordbox_check"), groups["rekordbox"])]
                      if "rekordbox" in groups else []),
    }
    known = [key for key, _ in SECTIONS]
    rest = [part(key, words.section_title(key), rows)
            for key, rows in sorted(counted.items(), key=lambda kv: known.index(kv[0]) if kv[0] in known else len(known))]
    return [{"key": key, "parts": found} for key, found in parts.items() if found], rest


# the button that opens a song in To-do, by the list or Auto-upgrade part of the end screen its row stands in; under
# "Other changes" only a ready upgrade has one (`end_button`)
END_BUTTONS = {"needs_you": words.END_FIX, "refused": words.END_FIX, "waiting": words.END_REVIEW,
               "rekordbox": words.END_REVIEW}


def end_button(part: str, row: Mapping, state: dict, held: Collection[str]) -> str | None:
    """The button of one row of the end screen (`part` as in `words.end_detail`): None where there is nothing to do,
    and when To-do doesn't list the song now (hidden, gone from the list or from the records)."""
    if part == "other":
        act = words.END_REVIEW if row.get("section") == "upgrade_ready" else None
    else:
        act = END_BUTTONS.get(part)
    if act is None:
        return None
    key = row["track_id"]
    e = state["tracks"].get(key)
    if part == "rekordbox":  # To-do lists an open check by itself, which `in_todo` doesn't count
        listed = bool(e and e.get("rekordbox_check"))
    else:
        listed = in_todo(key, e, held, state.get("never") or {})
    return act if listed else None


# how many errors without a song the end screen says one by one; with more, the last of them is a count of the rest
TROUBLE_SHOWN = 5


def end_notes(results: Sequence[Mapping], auto: Mapping | None, upgrades: int, newest: bool, stopped: bool = False,
              unread: Sequence[str] = ()) -> list[dict]:
    """What the numbers of a run's end can't say (the shape `EndNote`), in the screen's order: the Auto-upgrade's line;
    what went wrong (errors that name no song, the playlists left unread: `unread`, as the run said it); the upgrades
    To-do has ready (`upgrades`, how many now); and the songs that wait or were only checked. A song is counted in one
    note. `newest`: this is the newest report, which alone tells the upgrades and the songs new since the preview; in an
    older run the latter wait like any other. A stopped run's own note already counts what the next sync takes up
    (`run_end`), so of the songs that wait only those over a daily limit are told here."""
    notes: list[dict] = []

    def note(key: str, text: str, act: str | None = None) -> None:
        notes.append({"key": key, "text": text, "act_text": act})

    def counted(key: str, n: int, name: str | None = None, act: str | None = None) -> None:
        if n:
            note(key, words.end_notes_text(key, n, name), act)

    if line := (auto or {}).get("line"):
        note("auto_upgrade", line)
    errors = [r["note"] for r in results if r.get("section") == "errors" and not r.get("track_id") and r.get("note")]
    shown = len(errors) if len(errors) <= TROUBLE_SHOWN else TROUBLE_SHOWN - 1
    for text in errors[:shown]:
        note("trouble", text)
    counted("trouble", len(errors) - shown)
    for said in unread:
        note("unread", said)
    if newest:
        counted("upgrades", upgrades, act=words.END_REVIEW)

    # why each song waits is its `queued` row's note; those the user left out are not news to them
    waits: dict[str, str] = {}
    for r in results:
        if r.get("section") == "queued" and r.get("note") != LEFT_OUT:
            waits.setdefault(r["track_id"], r.get("note"))
    paused, limit = Counter(), Counter()
    new_since = waiting = 0
    for why in waits.values():
        if why in LIMIT_WAITS:
            limit[LIMIT_WAITS[why]] += 1
        elif stopped:
            continue
        elif why in PAUSED_WAITS:
            paused[PAUSED_WAITS[why]] += 1
        elif why == NEW_SINCE_PREVIEW and newest:
            new_since += 1
        else:
            waiting += 1
    for name in SERVICE_NAMES.values():
        counted("paused", paused[name], name)
    for name in SERVICE_NAMES.values():
        counted("limit", limit[name], name)
    counted("new_since", new_since)
    counted("checked", len({r["track_id"] for r in results if r.get("section") == "checked" and r.get("track_id")}))
    counted("waiting", waiting)
    return notes


def run_detail(run_id: str, data: dict, state: dict, today: date, cover: Url | None = None,
               folder_order: list[str] | None = None, synced_since: Callable[[], bool] = lambda: False,
               folder_there: Callable[[str], bool] = lambda path: True, held: Collection[str] = (),
               newest: bool = True) -> dict:
    """The end screen of a run: totals, its lists and the rows it only counts (`end_lists`), what changed for rekordbox,
    upgrades waiting. Every row that is shown one by one (not the tracks still waiting, not those of `rest`) gets its
    `badge`, and its `cover_url` with `cover`; `folder_order`: the playlist folders in playlists.txt order, for the
    groups; `folder_there`: whether a folder of the music folder is on the disk. `section_labels`: the report's own title
    of every section (`report.SECTIONS`) and `part_labels` the titles of the Auto-upgrade parts that hold more than one
    section (`report.PART_LABELS`), so the window prints the engine's words. `said`: a crashed run's problem, in the
    words of its job's end. `notes`: `end_notes`; `newest`: no report is filed after this run's. `synced_since`: whether
    a sync ran after this run, asked only when the rest of a stopped one could be offered (`sync_rest`). Each row of the
    lists has its line (`detail_text`) and its button (`act_text`); `held`: the songs an open question waits on
    (`held_songs`), which To-do lists."""
    def shown(r: dict) -> dict:
        if not r.get("track_id") or r.get("section") == "queued":
            return r
        row = {**r, "badge": result_badge(r)}
        if cover is not None:
            row["cover_url"] = cover(r["track_id"], state["tracks"].get(r["track_id"]))
        return row

    raw = data.get("results") or []
    results = [shown(r) for r in raw]
    made = {id(r): row for r, row in zip(raw, results)}  # a row the lists hold as it came is decorated once
    sections: dict[str, list] = {}
    for r in results:
        sections.setdefault(r.get("section"), []).append(r)
    needs = [r for r in results if r.get("section") in PROBLEM_SECTIONS and r.get("track_id")]
    new_files = [r["path"] for r in results if r.get("section") in NEW_FILE_SECTIONS and r.get("path")]
    folders = sorted({p.rsplit("/", 1)[0] for p in new_files})
    summary = run_summary(run_id, data, today)
    lists, rest = end_lists(raw, summary["auto_upgrade"], folder_order or [], folder_there)
    phase = {x.get("track"): x for x in (summary["auto_upgrade"] or {}).get("results") or []}

    def end_row(part: str, r: dict) -> dict:
        row = made.get(id(r)) or shown(r)
        e = state["tracks"].get(row["track_id"])
        has_file = bool(e and e.get("path")) and not file_missing(e)
        return {**row, "detail_text": words.end_detail(part, row, phase.get(row["track_id"]), has_file),
                "act_text": end_button(part, row, state, held)}

    for found in lists:
        for part in found["parts"]:
            kind = part["key"] if found["key"] == "auto_upgrade" else found["key"]
            part["rows"] = [end_row(kind, r) for r in part["rows"]]
    stopped = summary["end"]["state"] == "stopped"
    notes = end_notes(raw, summary["auto_upgrade"], len(upgrade_ready_keys(state, held)), newest, stopped,
                      data.get("unread") or ())
    return {**summary, "lists": lists, "rest": rest, "notes": notes, "sections": sections, "needs_you": needs,
            "said": words.problem_words("crashed", CRASH_MESSAGE, None) if data.get("crashed") else None,
            "sync_rest": stopped and still_waiting(results) > 0 and not synced_since(),
            "for_rekordbox": {"new_files": len(new_files), "folders": folders},
            "upgrades_ready": sum(1 for e in state["tracks"].values() if e.get("upgrade") and e.get("in_playlists")),
            "report_md": f"reports/{run_id}.md", "queued": len(sections.get("queued", [])),
            "folder_order": list(folder_order or []),
            "section_labels": dict(SECTIONS), "part_labels": dict(PART_LABELS)}


# --- dashboard ---

def greeting(now: datetime) -> str:
    if now.hour < 5 or now.hour >= 18:
        return "Good evening"
    return "Good morning" if now.hour < 12 else "Good afternoon"


def folder_bars(state: dict, folder_order: list[str]) -> list[dict]:
    """Per playlist folder (playlists.txt order): tracks in playlists and their qualities (`DashboardFolder`)."""
    songs: dict = {}
    for e in state["tracks"].values():
        if e.get("in_playlists"):
            songs.setdefault(e.get("folder"), []).append(e)
    out = []
    for folder in folder_order:
        entries = songs.get(folder, [])
        by = quality_counts(entries)
        share = share_of(by)
        out.append({"folder": folder, "tracks": len(entries), "lossless_share": share, "by_quality": by,
                    "by_quality_text": quality_split(by, 0), "count_text": folder_count(len(entries), share),
                    "tip_text": folder_tip(folder, len(entries), share, by["missing"])})
    return out


def day_card(outlook: Mapping, day: Mapping | None, up_to_date: bool) -> dict:
    """The Dashboard's day card (`DashboardReady`): the bar of the whole day and the limit in words. `outlook`:
    `next_sync`'s, so the bar speaks of the songs `run_tracks` does; `day`: `day_limit`'s. Without a daily limit the bar
    is the outlook's own, and there is none at all while the library is up to date."""
    if day is None:
        return {"day_bar": None if up_to_date else outlook["day_bar"], "limits_text": None, "limits_tip_text": None}
    # a whole day without a part is a plain bar without one, so the outlook's words for an empty bar hold for it too
    bar = day_bar(outlook["today"], outlook["later"], outlook["later_days"], outlook["day_bar"]["text"], day["used"],
                  day["allowance"])
    return {"day_bar": bar,
            "limits_text": words.day_limit_text([a["name"] for a in day["accounts"]], day["allowance"]),
            "limits_tip_text": words.day_limit_tip(day["accounts"])}


def needs_you(state: dict) -> dict:
    never = state.get("never") or {}
    live = [(k, e) for k, e in state["tracks"].items() if e.get("in_playlists") and not e.get("hidden")]
    ups = [e for e in state["tracks"].values() if e.get("upgrade") and e.get("in_playlists")]
    swappable = sum(1 for e in ups if (e["upgrade"].get("alignment") or {}).get("result") in ("exact", "shifted"))
    return {"upgrades": len(ups), "upgrades_text": upgrades_ready(len(ups)), "swappable": swappable,
            "not_found": sum(1 for k, e in live if e.get("status") == "missing" and k not in never),
            "weak": sum(1 for _, e in live if quality_class(e) == "weak")}


def dashboard(state: dict, settings: Settings, read: ReadView, reports: list[tuple[str, dict]], folder_order: list[str],
              setup: dict, today: date, now: datetime, reading: bool, logins: Sequence[tuple[str, bool]] = (),
              lines: Sequence[pf.Row] = (), places: Places | None = None) -> dict:
    """The start page. `reports`: the `LAST_RUNS` + 1 newest are enough (`runs`): what `last_runs` lists and
    `has_more_runs` asks. `places`: `song_places`, as `sync_preview` takes it; only a switched-off collection makes it
    decide anything here (`next_sync`), so a caller with none switched off may pass None."""
    money = budget(state, settings, today)
    m = moneys(state, settings, today)
    prep = read.prep
    ready = None
    todo = planned(prep, state)[0]
    if prep is not None:
        outlook = next_sync(plan_rows(prep, todo, settings.scope_off, settings.weekly_off, plan_index(prep, places)), m)
        ready = {"counts": plan_counts(todo), "actions": len(todo),
                 **estimate(todo, gate(m), split(downloads_in(todo), m)),
                 **{k: outlook[k] for k in NEXT_SYNC_FIELDS},
                 **day_card(outlook, day_limit(m), not todo),
                 "up_to_date_text": None if todo else up_to_date_text(prep)}
    history = runs(reports, today)
    folders = folder_bars(state, folder_order)
    empty = None
    if not setup["playlists"]:
        empty = "no_playlists"
    elif not setup["complete"]:
        empty = "not_set_up"
    elif not state["tracks"]:
        empty = "empty_library"
    return {"greeting": greeting(now), "read_status": read_status(read, now, reading, logins, lines),
            "tiles": {"lossless": lossless_share(state), "qobuz_today": money,
                      "still_to_load": still_to_load(prep, gate(m), state),
                      "account_today": next((c for c in limit_cards(state, settings, today) if c["set_up"]), None)},
            "ready": ready, "needs_you": needs_you(state), "folders": folders,
            "folders_text": playlists_count(len(folders)),
            "last_runs": history[:LAST_RUNS], "has_more_runs": len(history) > LAST_RUNS,
            "next_checks": sum(1 for a in todo if a.kind == "upgrade") if prep else None,
            "empty": empty}


# --- Download limits ---

def _signals(state: dict, today: date, service: str = "qobuz", seen: str | None = None) -> list[dict]:
    """The warning signs of the last SIGNAL_DAYS days. Each also says whether it came after the user's last "Got it"
    (`new`) and in how many days it drops out of the window (`clears_in`, 1 = tomorrow)."""
    since = (today - timedelta(days=SIGNAL_DAYS - 1)).isoformat()
    return [{**s, "new": seen is None or s.get("time", "") > seen,
             "clears_in": SIGNAL_DAYS - (today - date.fromisoformat(s["time"][:10])).days}
            for s in state.get(f"{service}_usage", {}).get("signals", [])[-KEEP_SIGNALS:]
            if s.get("time", "") >= since]


def limit_cards(state: dict, settings: Settings, today: date) -> list[dict]:
    """The three cards on top of the Download limits page, always all three (spec §6). A card is `paused` while the
    service's stored streak says stopped (until the next sync starts); an account's also on a day it signalled an
    auto-stop, because that day the reads of Liked music stay away from it too (`pacing.account_paused`)."""
    up = services_of(settings)
    out = []
    for service in SERVICES:
        card = {"service": service, "name": SERVICE_NAMES[service], "set_up": service in up, "used": 0,
                "allowance": 0, "warnings": 0, "new_warnings": 0, "paused": False}
        if service in up:
            m = budget(state, settings, today, service)
            signals = _signals(state, today, service, settings.warnings_seen.get(service))
            card.update(used=m["used"], allowance=m["allowance"], warnings=len(signals),
                        new_warnings=sum(1 for s in signals if s["new"]),
                        paused=streak_stopped(state, service) or (service in ACCOUNTS and any(
                            s["kind"] == "auto_stop" and s["time"][:10] == today.isoformat() for s in signals)))
        out.append({**card, "status": service_status(card)})
    return out


def service_status(card: dict) -> dict | None:
    """A card's state, colour plus words: paused today (problem), new warnings (warn), else all good (good; warnings
    already seen keep it good). None when the service is not set up."""
    if not card["set_up"]:
        return None
    tone = "problem" if card["paused"] else "warn" if card["new_warnings"] else "good"
    return {"tone": tone, "text": card_status_text(card["paused"], card["new_warnings"], card["warnings"])}


def default_service(cards: list[dict]) -> str:
    """The service the page opens on without one asked for: the first set up in quality order, else Qobuz."""
    return next((c["service"] for c in cards if c["set_up"]), "qobuz")


def extra_options(saved: int, most: int) -> list[dict]:
    """The amounts "Extra just for today" offers: 0, 5, 10, 20, 40 and the saved extra (another amount can be saved
    from the Terminal), none above `most`, ascending."""
    return [{"amount": n, "label": extra_label(n)} for n in sorted({0, 5, 10, 20, 40, saved}) if n <= most]


def zone_rows(zones: list[dict]) -> list[dict]:
    """The zones with their colour and the limits they cover."""
    return [{**z, "tone": ZONE_TONES[i], "range_text": zone_range(z, i == 0, i == len(zones) - 1)}
            for i, z in enumerate(zones)]


def usage_day(day: dict, zones: list[dict], last: bool, today: str) -> dict:
    """One of the 14 days with the zone its downloads fall in (none: careful), its colour and its words."""
    i = zone_index(day["used"], zones)
    return {**day, "zone": zones[i]["name"], "tone": ZONE_TONES[i], "today": last,
            "label_text": day_label(day["date"], last),
            "tooltip_text": day_tooltip(day["date"], day["used"], zones[i]["name"], today)}


def backlog(usage: dict) -> dict:
    """The backlog beside today: the tracks still to load and when they are done at the saved limit. The count is None
    for an account behind Qobuz."""
    still, behind = usage["still_to_load"], usage["behind"]
    count = None if behind else still["count"] or 0
    return {"count": count, "unit_text": backlog_unit(count),
            "line_text": backlog_line(behind, count or 0, still["fits_today"], still["days"], usage["setting"]["limit"]),
            "done": not behind and (not count or bool(still["fits_today"]))}


def _compare(value: str, unit: str, was: str | None, better: bool) -> dict:
    return {"value_text": value, "unit_text": unit, "was_text": instead_of(was) if was else None, "better": better}


def compare_days(next_days: int, saved_days: int) -> dict:
    """A number of days beside the saved setting's: better when fewer, `was_text` only when it differs."""
    return _compare(str(next_days), day_unit(next_days), None if next_days == saved_days else days_count(saved_days),
                    next_days < saved_days)


def compare_run(next_min: int, saved_min: int) -> dict:
    """A run's length beside the saved setting's: better when shorter, `was_text` only when the words differ."""
    value, unit = minutes_estimate(next_min)
    was = estimate_text(saved_min)
    return _compare(value, unit, None if estimate_text(next_min) == was else was, next_min < saved_min)


def signals_by_kind(service: str, signals: list[dict], paused: bool, today: str) -> list[dict]:
    """One row per kind of the service: the kinds that happened first, by their newest sign, newest first; then the
    quiet ones in the service's order."""
    bad, quiet = [], []
    for order, kind in enumerate(SERVICE_SIGNALS[service]):
        of = sorted((g for g in signals if g["kind"] == kind), key=lambda g: g["time"], reverse=True)
        if not of:
            quiet.append({"kind": kind, "ok": True, "title": signal_title(kind, True), "count": 0, "latest_text": None,
                          "new": False, "clears_in": None, "clears_text": None, "tone": "good"})
            continue
        clears = max(g["clears_in"] for g in of)
        bad.append({"kind": kind, "ok": False, "title": signal_title(kind, False), "count": len(of),
                    "latest_text": signal_latest(of[0]["time"], of[0]["message"], today),
                    "new": any(g["new"] for g in of), "clears_in": clears, "clears_text": clears_text(clears),
                    "tone": "problem" if kind == "auto_stop" and paused else "warn", "_time": of[0]["time"], "_order": order})
    bad.sort(key=lambda r: (r["_time"], r["_order"]), reverse=True)  # the same minute: the later kind first
    return [{k: v for k, v in r.items() if k not in ("_time", "_order")} for r in bad] + quiet


def suggestion(usage: dict) -> dict | None:
    """A slower limit to try when at least two new signs from the last 7 days point at going too fast (one failed
    search is noise) and the saved limit is above the careful zone: the top of careful. The most frequent kind names
    it; on a tie not `auto_stop`, then the first in the signals' order."""
    careful = usage["setting"]["zones"][0]["to"]
    if usage["setting"]["limit"] <= careful:
        return None
    recent = [g["kind"] for g in usage["signals"] if g["new"] and g["clears_in"] >= 8 and g["kind"] in PACE]
    if len(recent) < 2:
        return None
    kind = min(dict.fromkeys(recent), key=lambda k: (-recent.count(k), k == "auto_stop"))
    return {"limit": careful, "text": limit_suggestion(usage["name"], kind, recent.count(kind)),
            "tone": "problem" if usage["paused"] else "warn"}


STREAM_SOURCES = ("youtube_music", "soundcloud", "youtube")
ACCOUNT_SOURCE = {"youtube": "youtube_music", "soundcloud": "soundcloud"}  # the source each account downloads


def _card_state(card: dict) -> str | None:
    if card["paused"]:
        return "paused"
    if card["allowance"] and card["used"] >= card["allowance"]:
        return "used_up"
    return None


SPOTIFY_DONE_STATES = ("connected", "left_out")  # the states in which Setup counts the Spotify step done


def spotify_view(app: bool, login: bool, user: str | None, skipped: bool, used: bool) -> dict:
    """Spotify's state for Settings and `login list`: `connected` (a token with a refresh token), else `left_out`
    ("I don't use Spotify" was chosen, and no switched-on playlists.txt line is Spotify's: then the missing login is the
    problem it is), else `not_connected` (a Client ID is saved), else `not_set_up`. `used`: a switched-on Spotify line.
    `user`: the saved account name, only shown while connected. Its words and marks: the sentence, the panel's headline,
    Settings' row line, the mark, the card's frame and the note under the headline. `app`: the Client ID is saved (the panel
    offers its form, or sends the person to Setup, by it)."""
    if login:
        state = "connected"
    elif skipped and not used:
        state = "left_out"
    else:
        state = "not_connected" if app else "not_set_up"
    name = user if login else None
    text = (SPOTIFY_STATE["connected"].format(user=name) if name else SPOTIFY_STATE_NO_NAME) if login else SPOTIFY_STATE[state]
    return {"state": state, "app": app, "user": name, "text": text,
            "tone": {"connected": "good", "left_out": "none"}.get(state, "problem"),
            "card_tone": {"connected": "good", "left_out": "default"}.get(state, "problem"),
            "title_text": spotify_title(state, name), "note_text": spotify_note(state), "row_text": spotify_row(state, name)}


def liked_music_panel(youtube_music: Mapping) -> dict:
    """What the YouTube Music panel shows of Liked music: the switch (on only with a YouTube login to read it with), whether
    "Add Liked music to my playlists" is offered (on, and no line listed yet) and the switch's second line. `youtube_music`:
    `liked_music`, `can_turn_on` and `listed` as `setup_status` says them."""
    can = youtube_music["can_turn_on"]
    return {"on": can and youtube_music["liked_music"], "can_add": can and youtube_music["liked_music"] and not youtube_music["listed"],
            "sub_text": liked_music_sub(can)}


def update_words(update: Mapping) -> dict:
    """The words of the update check's answer: the About row's state, the link's text and the panel's word for an app that
    is the newest (None without them)."""
    return {"about_text": update_about(update["state"], update["latest"]),
            "link_text": update_link(update["state"], update["latest"], update["url"]),
            "panel_text": update_panel(update["state"])}


def download_tools_words(download_tools: Mapping) -> list[dict]:
    """The download tools as `setup_check_tools` answers them, in order, each with its name and how the Programs card says
    its version (`download_tools`: name -> the tool, as `tool_updates.status` says it)."""
    return [{"name": name, **tool, "value_text": tool_value(tool["version"], tool["source"])}
            for name, tool in download_tools.items()]


def tool_fixes(found: Mapping[str, bool], hints: Mapping[str, str]) -> dict[str, str | None]:
    """The Terminal line under each missing program, once per command: ffprobe comes with ffmpeg, so a missing pair shows
    `brew install ffmpeg` only under ffmpeg. A hint is cut to its `brew install ...` when it has one, else it is the line
    itself; null for a program that is found or has no hint. `found`: name -> found, in order; `hints`: name -> how to get it."""
    seen: set[str] = set()
    out: dict[str, str | None] = {}
    for name, ok in found.items():
        hint = hints.get(name)
        out[name] = None
        if ok or not hint:
            continue
        line = (re.search(r"brew install \S+", hint) or [hint])[0]
        if line not in seen:
            out[name] = line
            seen.add(line)
    return out


def tools_tone(tools: Mapping[str, bool]) -> str:
    """The programs' mark as a whole (Settings' Programs row, Setup's card): `problem` while any is missing, else `good`."""
    return "good" if all(tools.values()) else "problem"


def tools_fix_text(tools: Mapping[str, bool]) -> str | None:
    """What to do with the Terminal lines under the missing programs (Settings' Programs card, Setup's Programs step):
    the sentence while any program is missing, else None."""
    return None if all(tools.values()) else TOOLS_FIX_TEXT


def tool_rows(tools: Mapping[str, bool], hints: Mapping[str, str]) -> list[dict]:
    """The programs Discjockey needs, in order, each with its mark (`good` found, `problem` missing), what it does, Setup's
    line and the line to type while it is missing (`tools`: name -> found; `hints`: name -> how to get it, as
    `setup_check_tools` says them)."""
    fixes = tool_fixes(tools, hints)
    return [{"name": name, "found": found, "tone": tools_tone({name: found}), "purpose_text": tool_purpose(name),
             "line_text": tool_line(name, found), "fix": fixes[name]} for name, found in tools.items()]


def _yt_dlp(download_tools: Mapping | None) -> Mapping:
    return (download_tools or {}).get("yt-dlp") or {}


def tools_waiting(download_tools: Mapping | None) -> dict:
    """What the Programs card says while a yt-dlp waits for Discjockey to be opened again (`waiting` is set): the card's
    title and its two notes (before and after Quit); nothing when none waits or the download tools can't be read.
    `download_tools`: name -> the tool, as `tool_updates.status` says it."""
    waiting = _yt_dlp(download_tools).get("waiting")
    return {"needs_reopen": waiting is not None, "reopen_title": REOPEN_TITLE if waiting is not None else None,
            "reopen_text": reopen_text(waiting, False) if waiting is not None else None,
            "reopen_quit_text": reopen_text(waiting, True) if waiting is not None else None}


def tools_back(download_tools: Mapping | None) -> dict:
    """Go back to the earlier yt-dlp: its link's words and the question before it. Offered (`back_confirm`) only while one is
    there to go back to (`previous` is set) and no yt-dlp waits for a reopen: Go back would only cancel that one, so the
    person reopens first. Nothing when the download tools can't be read."""
    yt = _yt_dlp(download_tools)
    previous = yt.get("previous")
    offered = previous is not None and yt.get("waiting") is None
    return {"back_text": tools_back_text(previous) if offered else None,
            "back_confirm": {"title": tools_back_title(previous), "body": TOOLS_BACK_BODY, "confirm_label": TOOLS_BACK_LABEL,
                             "tone": "primary"} if offered else None}


SETTINGS_ROW_ORDER = ("qobuz", "youtube", "soundcloud", "spotify", "youtube_music", "music", "folders", "upgrades",
                      "programs", "about", "reports")  # the Settings list, top to bottom (`SettingsRowId`)


def settings_rows(status: Mapping, downloads: Mapping, spotify: Mapping, update: Mapping, reports: int, home: str) -> dict:
    """The Settings list: each row's mark, line and card frame, and the row `#/settings` opens (the first whose mark is
    `problem` or `warn`, else Qobuz). `status`: `setup_status`'s own facts (`music`, `tools`, `auto_upgrade`, `version`,
    `youtube_music`); `downloads` and `spotify`: `downloads_view`'s two parts; `update`: the update check's answer;
    `reports`: how many sync reports there are (a count of the files in the reports folder: a damaged one counts, the runs
    list leaves it out); `home`: the home folder (`~` in a path). No `folders` row: its line counts a running import
    live, so the window reads it from the watched folders itself."""
    missing = [name for name, found in status["tools"].items() if not found]
    music = status["music"]
    facts = {
        "spotify": {"state": spotify["state"], "user": spotify["user"]},
        "youtube_music": {"liked_music": status["youtube_music"]["liked_music"]},
        "music": {"state": music["state"], "path": music["path"], "home": home},
        "upgrades": {"auto_upgrade": status["auto_upgrade"]},
        "programs": {"missing": missing},
        "about": {"version": status["version"], "about_text": update_words(update)["about_text"]},
        "reports": {"count": reports},
    }
    marks = {
        "spotify": (spotify["tone"], spotify["card_tone"]),
        "youtube_music": ("good", "default"),
        "music": {"ok": ("good", "good"), "missing": ("problem", "default")}.get(music["state"], ("none", "default")),
        "upgrades": ("good" if status["auto_upgrade"] else "none", "default"),
        "programs": (tools_tone(status["tools"]), "default"),
        "about": (None, "default"),  # no state to mark, unlike `none`, which draws the ring of "not set up"
        "reports": (None, "default"),
    }
    rows = []
    for row in SETTINGS_ROW_ORDER:
        if row == "folders":
            continue
        if row in downloads:
            facts[row], marks[row] = downloads[row], (downloads[row]["tone"], downloads[row]["card_tone"])
        tone, card_tone = marks[row]
        rows.append({"id": row, "tone": tone, "line_text": settings_row_line(row, facts[row]), "card_tone": card_tone})
    attention = next((r["id"] for r in rows if r["tone"] in ("problem", "warn")), "qobuz")
    return {"rows": rows, "attention": attention}


def downloads(state: dict, settings: Settings, qobuz_signed_in: bool, profile_names: dict, today: date) -> dict:
    """Each download source's state and the library counted by rung: the source ladder and the account panels in
    Settings and Setup (spec settings-setup §4, §6.4). `profile_names`: service -> the display name of its saved
    browser profile (None when it has none or it can't be read)."""
    cards = {c["service"]: c for c in limit_cards(state, settings, today)}
    iso_today = today.isoformat()
    live = [e for e in state["tracks"].values() if e.get("in_playlists") and not e.get("hidden")]
    lossy = [e for e in live if e.get("status") == "not_lossless" and e.get("source") in STREAM_SOURCES]

    def premium(e: dict) -> bool:
        return (e.get("source_kbps") or 0) >= PREMIUM_MIN_KBPS

    qcheck = settings.qobuz_last_check
    if settings.qobuz_skipped:
        qstate = "skipped"
    elif not qobuz_signed_in or (qcheck and not qcheck["ok"]):
        qstate = "off"
    else:
        qstate = _card_state(cards["qobuz"]) or "on"
    out = {"qobuz": {"state": qstate, "last_check": dict(qcheck) if qcheck else None,
                     "tracks": sum(1 for e in live if e.get("source") == "qobuz")}}
    for service in ACCOUNTS:
        a = settings.accounts.get(service)
        check = dict(a.last_check) if a and a.last_check else None
        if a is None:
            st = "off"
        elif check and not check["ok"]:
            st = {"no_premium": "no_premium", "cookies_unreadable": "unreadable"}.get(check["problem"], "off")
        else:
            st = _card_state(cards[service]) or "on"
        out[service] = {"state": st, "browser": a.browser if a else None,
                        "browser_name": BROWSERS[a.browser] if a else None, "profile": a.profile if a else None,
                        "profile_name": profile_names.get(service) if a else None, "last_check": check,
                        "tracks": sum(1 for e in lossy if e["source"] == ACCOUNT_SOURCE[service] and premium(e))}
    out["library"] = {"lossless": sum(1 for e in live if e.get("status") == "lossless"),
                      "account": sum(1 for e in lossy if premium(e)),
                      "free": sum(1 for e in lossy if not premium(e))}
    share = qobuz_share(out)
    out["library"]["total"] = share["total"]
    out["qobuz"].update(account_view("qobuz", out["qobuz"], out, iso_today), share=share["share"],
                        share_text=share["share_text"])
    for service in ACCOUNTS:
        out[service]["download_account"] = service in settings.download_accounts
        out[service]["sign_out_confirm"] = sign_out_confirm(service)
        out[service]["unreadable"] = (
            unreadable_offer(service, out[service]["browser"], out[service]["profile"])
            if out[service]["state"] == "unreadable" and out[service]["browser"] else None)
        out[service].update(account_view(service, out[service], out, iso_today))
    out["keychain_text"] = keychain_texts(out[service] for service in ACCOUNTS)
    out.update(ladder(out))
    return out


def _account_tone(service: str, rung: Mapping) -> str:
    """The mark of a download source's state: `good` signed in, `warn` something to look at (paused, used up, Go+ not
    confirmed), `problem` the login is gone or can't be read, `none` nothing to say (not set up, left out, YouTube
    without Premium: it never downloads, so no tick)."""
    state = rung["state"]
    if state == "on":
        return "good"
    if state in ("paused", "used_up"):
        return "warn"
    if state == "no_premium":
        return "none" if service == "youtube" else "warn"
    if state == "unreadable":
        return "problem"
    if state == "skipped":
        return "none"
    if service == "qobuz":
        return "problem" if rung["last_check"] and not rung["last_check"]["ok"] else "none"
    return "problem" if rung["browser"] else "none"  # a login saved and lost, or none ever


def account_view(service: str, rung: Mapping, downloads: Mapping, today: str) -> dict:
    """What a download source's panel, Settings' row and Setup's card say of its state: the name, the mark and the card's
    frame, whether it works, where it links, its four lines and what it brought in. `rung`: the source's own part of
    `downloads` (as built, before these fields), `downloads` the whole (the library counts), `today` an ISO date."""
    state = rung["state"]
    tone = _account_tone(service, rung)
    out = {"name": SERVICE_TITLES[service], "tone": tone,
           "card_tone": tone if tone in ("good", "warn", "problem") else "default",
           "works": state in ("on", "paused", "used_up"), "href_kind": "limits" if state in ("paused", "used_up") else None,
           "row_text": account_row(service, rung, today), "compact_text": account_compact(service, rung, today),
           "title_text": account_title(service, rung), "sub_text": account_sub(service, rung, today),
           "gain_text": gain_line(service, downloads)}
    if service != "qobuz":
        out.update(gain_caption_text=gain_caption(service), plan_text=PLAN[service], gain_with_kbps=GAIN_KBPS["with"],
                   gain_without_kbps=GAIN_KBPS["without"], gain_without_share=gain_without_share())
    return out


def qobuz_share(downloads: Mapping) -> dict:
    """Qobuz's share of the library: the live tracks counted by rung (`total`), the part from Qobuz (at most all of
    them; None while the library is empty) and the stat card's label."""
    lib = downloads["library"]
    total = lib["lossless"] + lib["account"] + lib["free"]
    return {"share": min(1, downloads["qobuz"]["tracks"] / total) if total else None, "total": total,
            "share_text": qobuz_share_text(total)}


def sign_out_confirm(service: str) -> dict:
    """The question before Sign out forgets an account's login."""
    return {"title": sign_out_title(service), "body": SIGN_OUT_BODY, "confirm_label": SIGN_OUT_LABEL, "tone": "danger"}


# --- the login the account panel offers (find_logins, the sign-in) ---

def keychain_texts(accounts: Iterable[Mapping]) -> dict[str, str]:
    """The keychain warning of each Chromium browser macOS has not asked about yet, by browser id: it is asked once,
    at the first check of a saved YouTube or SoundCloud login read from that browser, so a browser with such a
    check (`accounts`: each saved account's `browser` and `last_check`) has no entry. Built at every `downloads`, so
    it is as current as the saved checks, whichever offer the panel holds."""
    checked = {a["browser"] for a in accounts if a["browser"] and a["last_check"]}
    return {b: hint for b in CHROMIUM if (hint := keychain_hint(b, b in checked))}


def _offer(service: str, kind: str, browser: str | None, browser_name: str | None, profile: str | None,
           profile_name: str | None, searched: list[str], default_name: str | None) -> dict:
    """One offer with its words; `default_name` is the Mac's default browser. An `unreadable` Safari needs Full Disk
    Access (only the person can give it): the one fact the words and the panel's main button both go by."""
    offer = {"kind": kind, "browser": browser, "browser_name": browser_name, "profile": profile,
             "profile_name": profile_name, "searched": searched,
             "needs_full_disk_access": kind == "unreadable" and browser == "safari"}
    return {**offer, "text": login_offer_text(service, offer), "hint_text": login_offer_hint(service, offer, default_name)}


def unreadable_offer(service: str, browser: str, profile: str | None) -> dict:
    """The offer while macOS keeps a browser's logins shut."""
    return _offer(service, "unreadable", browser, BROWSERS[browser], profile, None, [], None)


def browser_order(b: Mapping) -> tuple[bool, str]:
    """The order browsers are offered in: the Mac's default first, then by name."""
    return (not b["default"], b["name"])


def login_offer(service: str, browsers: list[dict]) -> dict:
    """The login offered first (`find_logins`' `browsers`): the first signed-in profile of a readable browser; else a
    `none` offer naming the browsers looked in (the first of them is the one Sign in opens); when macOS keeps every
    browser shut, the first of them; with no browser at all, a `none` offer without one."""
    order = sorted(browsers, key=browser_order)
    default = next((b["name"] for b in order if b["default"]), None)
    readable = [b for b in order if b["problem"] != "no_access"]
    for b in readable:
        p = next((p for p in b["profiles"] if p["signed_in"]), None)
        if p:
            return _offer(service, "found", b["id"], b["name"], p["id"], p["name"] if len(b["profiles"]) > 1 else None,
                          [], default)
    if readable:
        return _offer(service, "none", readable[0]["id"], readable[0]["name"], None, None,
                      [b["name"] for b in readable], default)
    if order:
        return _offer(service, "unreadable", order[0]["id"], order[0]["name"], None, None, [], default)
    return _offer(service, "none", None, None, None, None, [], default)


def login_menu(service: str, browsers: list[dict]) -> list[dict]:
    """The "Use another browser" menu: a row for every browser and profile (a browser without profiles gives one row
    named by the browser), the default browser first; each row with the offer picking it makes."""
    default = next((b["name"] for b in browsers if b["default"]), None)
    out = []
    for b in sorted(browsers, key=browser_order):
        no_access = b["problem"] == "no_access"
        profiles = b["profiles"] or [{"id": None, "name": b["name"], "signed_in": False}]
        many = len(profiles) > 1
        for i, p in enumerate(profiles):
            signed_in = not no_access and p["signed_in"]
            name = p["name"] if many else None
            if no_access:
                offer = _offer(service, "unreadable", b["id"], b["name"], p["id"], None, [], default)
            elif signed_in:
                offer = _offer(service, "found", b["id"], b["name"], p["id"], name, [], default)
            else:
                offer = _offer(service, "none", b["id"], b["name"], p["id"], name,
                               [browser_label(b["name"], name)], default)
            out.append({"key": f"{b['id']}:{p['id'] if p['id'] is not None else f'#{i}'}",
                        "label": login_choice_label(b["name"], name),
                        "note_text": login_choice_note(no_access, signed_in, b["default"]), "good": signed_in,
                        "browser": b["id"], "browser_name": b["name"], "profile": p["id"], "profile_name": name,
                        "signed_in": signed_in, "no_access": no_access, "offer": offer})
    return out


def sign_in_offer(service: str, phase: str, browser: str, default_name: str | None) -> dict:
    """What a sign-in event carries: the words of its phase and the `none` offer for its browser, which the panel shows
    if the sign-in ends without a login."""
    name = BROWSERS[browser]
    return {"text": sign_in_phase(phase, name), "hint_text": sign_in_hint(phase),
            "offer": _offer(service, "none", browser, name, None, None, [name], default_name)}


def check_tone(check: Mapping) -> str:
    """The mark of a login check: `good` when it works, `warn` without Premium or Go+, else `problem`."""
    return "good" if check["ok"] else "warn" if check["problem"] == "no_premium" else "problem"


def check_unreadable(service: str, browser: str, profile: str | None, check: Mapping) -> dict | None:
    """The offer after a check macOS refused for Safari (the panel offers Full Disk Access); None otherwise."""
    if check["ok"] or check["problem"] != "cookies_unreadable" or browser != "safari":
        return None
    return unreadable_offer(service, browser, profile)


def _chip_tone(state: str) -> str:
    return "good" if state == "on" else "warn" if state in ("no_premium", "paused", "used_up") else "none"


def ladder(downloads: Mapping) -> dict:
    """The source ladder: four rungs, best first, each with whether it is there and what it says (full and compact), and
    the one line under it. Downloads decide the Premium rung: an account that is no download account
    (`download_account` false: a YouTube login kept only for Liked music) is `off` there, whatever its login says; one
    that is lights the rung when it is signed in, or (SoundCloud) saved without confirmed Go+, which the engine still
    uses. Qobuz is there while signed in, also paused or used up (it comes back by itself)."""
    chips = [{"service": s, "state": downloads[s]["state"] if downloads[s]["download_account"] else "off"}
             for s in ACCOUNTS]
    state = {c["service"]: c["state"] for c in chips}
    seen = {"qobuz": downloads["qobuz"]["state"], **state,
            "accounts": any(state[s] == "on" or (s == "soundcloud" and state[s] == "no_premium") for s in ACCOUNTS)}
    for c in chips:
        c.update(tone=_chip_tone(c["state"]), label_text=ladder_chip_label(c["service"], c["state"]),
                 href_kind="limits" if c["state"] in ("paused", "used_up") else None)
    lit = {"qobuz": seen["qobuz"] in ("on", "paused", "used_up"), "own": True, "premium": seen["accounts"], "free": True}
    return {"ladder": [{"rung": r, "lit": lit[r], "text": ladder_rung_text(r, seen, False),
                        "compact_text": ladder_rung_text(r, seen, True), "chips": chips if r == "premium" else []}
                       for r in ("qobuz", "own", "premium", "free")],
            "ladder_text": ladder_line(seen)}


def _acquisitions(prep, state: dict) -> int | None:
    return sum(1 for a in planned(prep, state)[0] if a.kind == "acquire") if prep else None


def _what_if_numbers(service: str, limit: int, extra_today: int, state: dict, settings: Settings, rest: int | None,
                     today: date) -> dict:
    """The numbers of a daily limit (and a one-time extra) of one service: today's allowance and what is left of it, the
    days for the `rest` of the downloads (None for an account behind Qobuz, where Qobuz decides, and before a read) and
    the run's length."""
    trial = settings.with_limit(service, limit, today.isoformat() if extra_today else None, extra_today)
    money = moneys(state, trial, today)
    behind = service not in counting(money)
    g = gate(money)
    per_run = min(limit, rest) if rest is not None else limit
    return {"allowance_today": money[service]["allowance"], "remaining_today": money[service]["remaining"],
            "days_to_load": None if rest is None or behind else days_to_load(rest, g["remaining"], g["limit"]),
            "run_minutes": run_minutes(per_run), "behind": "Qobuz" if behind else None}


def limits_what_if(service: str, limit: int, extra_today: int, state: dict, settings: Settings, prep,
                   today: date) -> dict:
    """What a daily limit (and a one-time extra) of one service would mean: assessment, days for the rest, run
    length, each beside the saved setting's. For an account behind Qobuz the days stay None: Qobuz decides them.
    The plan is read once (the downloads left do not depend on the limit), and the saved setting's numbers are the
    answer's own when the limit asked about is the saved one."""
    rest = _acquisitions(prep, state)
    saved_limit, saved_extra = settings.limit_of(service), settings.extra_of(service, today)
    now = _what_if_numbers(service, limit, extra_today, state, settings, rest, today)
    saved = now if (limit, extra_today) == (saved_limit, saved_extra) else _what_if_numbers(
        service, saved_limit, saved_extra, state, settings, rest, today)
    days = None if now["days_to_load"] is None or saved["days_to_load"] is None else compare_days(
        now["days_to_load"], saved["days_to_load"])
    return {"limit": limit, "extra_today": extra_today, "assessment": assessment(limit, service),
            "allowance_today": now["allowance_today"], "remaining_today": now["remaining_today"],
            "days_to_load": now["days_to_load"], "run_minutes": now["run_minutes"], "days_compare": days,
            "days_to_load_text": days_to_load_text(now["behind"]) if days is None else None,
            "run_compare": compare_run(now["run_minutes"], saved["run_minutes"])}


def signals_card(rows: list[dict], paused: bool) -> dict:
    """What the warning-signs card shows of its rows: how many kinds happened, whether any is after the last "Got it",
    and the card's colour before (problem while paused, warn when any is new, else default) and after "Got it" (problem
    while paused, else default)."""
    any_new = any(r["new"] for r in rows)
    return {"warning_kinds": sum(1 for r in rows if not r["ok"]), "any_new": any_new,
            "signals_tone": "problem" if paused else "warn" if any_new else "default",
            "signals_seen_tone": "problem" if paused else "default"}


def left_today(paused: bool, remaining: int) -> int:
    """What is left of today's allowance: nothing while the service is paused."""
    return 0 if paused else remaining


def days_used(days: list[dict]) -> int:
    """The downloads of the last 14 days (the `used` of each day)."""
    return sum(d["used"] for d in days)


def limits(service: str, state: dict, settings: Settings, prep, today: date) -> dict:
    """The Download limits page (spec §6): the three cards, and for a set-up service today's numbers, the last 14
    days, its setting, what it means and its warning signs."""
    cards = limit_cards(state, settings, today)
    page = {"service": service, "cards": cards, "default_service": default_service(cards),
            "any_set_up": any(c["set_up"] for c in cards)}
    if service not in services_of(settings):
        return {**page, "usage": None}
    money = moneys(state, settings, today)
    own = money[service]
    u = state.get(f"{service}_usage", {})
    days = u.get("days", {})
    iso_today = today.isoformat()
    zones = service_zones(service)
    last14 = [usage_day({"date": (today - timedelta(days=i)).isoformat(),
                         "used": days.get((today - timedelta(days=i)).isoformat(), 0)}, zones, i == 0, iso_today)
              for i in range(SIGNAL_DAYS - 1, -1, -1)]
    signals = _signals(state, today, service, settings.warnings_seen.get(service))
    summary = {k: 0 for k in SERVICE_SIGNALS[service]}
    for s in signals:
        if s.get("kind") in summary:
            summary[s["kind"]] += 1
    behind = None if service in counting(money) else "Qobuz"
    limit = settings.limit_of(service)
    paused = next(c["paused"] for c in cards if c["service"] == service)
    rows = signals_by_kind(service, signals, paused, iso_today)
    total = days_used(last14)
    usage = {
        "service": service, "name": SERVICE_NAMES[service], "behind": behind,
        "today": own, "days": last14,
        "still_to_load": still_to_load(prep, gate(money), state) if behind is None
        else {"count": None, "days": None, "fits_today": None},
        "setting": {"limit": limit, "extra_today": settings.extra_of(service, today),
                    "recommended": DEFAULT_LIMITS[service], "zones": zone_rows(zones), "min": 1,
                    "max": MAX_LIMIT, "extra_max": MAX_EXTRA,
                    "extra_options": extra_options(settings.extra_of(service, today), MAX_EXTRA)},
        "assessment": assessment(limit, service),
        "what_if": limits_what_if(service, limit, settings.extra_of(service, today), state, settings, prep, today),
        "signals": signals, "signal_summary": summary, "last_download": u.get("last_download"),
        "paused": paused, "left_today": left_today(paused, own["remaining"]),
        "today_text": today_line(own["limit"], own["carry_over"], own["extra"]),
        "last_download_text": last_download(u.get("last_download"), iso_today),
        "days_used": total, "days_used_text": downloads_count(total),
        **signals_card(rows, paused), "signals_by_kind": rows,
        "watched_text": watched_text([signal_title(k, True) for k in SERVICE_SIGNALS[service]])}
    usage["backlog"] = backlog(usage)
    usage["suggestion"] = suggestion(usage)
    return {**page, "usage": usage}


# --- one track ---

Url = Callable[[str, dict], "str | None"]  # (track id, entry) -> URL, or None
NOT_IN_PLAYLIST = "__not_in_playlist__"
CUE_TEXT = {"exact": "matches exactly, cues stay", "different": "doesn't match: would be a new rekordbox entry",
            "unknown": "could not compare the two versions"}


def is_own_file(e: dict) -> bool:
    """A file of the user's own that the import found (its file row is placed by "import"), not one bought through a
    sync: its source is "manual" like a bought file's, but it was never bought by Discjockey."""
    return e.get("source") == "manual" and e.get("placed_by") == "import"


def track_row(track_id: str, e: dict, cover: Url | None = None) -> dict:
    source = e.get("source")
    # an own file has no added day from a playlist: the day Discjockey first saw the file stands in
    added = e.get("added") or (e.get("first_seen") if is_own_file(e) else None)
    return {"track_id": track_id, "artist": e["artist"], "title": e["title"], "folder": e["folder"] or "",
            "duration_s": round((e.get("duration_ms") or 0) / 1000, 1), "status": e["status"],
            "quality": quality_class(e), "quality_label": quality_label(e), "cutoff_hz": e.get("cutoff_hz"),
            "source": source,
            "source_name": (words.SHORT_OWN if is_own_file(e) else words.SHORT_SOURCE.get(source)) if source else None,
            "in_playlists": bool(e.get("in_playlists")), "own": is_own_file(e), "hidden": bool(e.get("hidden")),
            "upgrade_ready": bool(e.get("upgrade")), "path": e.get("path"), "added": added,
            "cover_url": cover(track_id, e) if cover else None, "rev": record_rev(e)}


def cue_text(alignment: dict | None, can_swap: bool = True) -> str:
    """The line under a parked better version: what the measurement says about the cue points, and what that means
    for the way it goes in. Only a swap (AIFF only) keeps the rekordbox entry and its cues; a file that cannot be
    swapped goes in as a new file, which rekordbox sees as a new entry; its Relocate offers only files of the same type
    (live test 2026-11-17), so the cues are set on the new entry."""
    a = alignment or {}
    result = a.get("result")
    ms = words.whole_ms(a.get("offset_ms"))
    if result == "shifted" and not ms:
        result = "exact"  # under half a ms is no difference: never "0 ms apart"
    if result in ("exact", "shifted") and not can_swap:
        same = "same edit" if result == "exact" else f"same edit, {ms} ms apart"
        return f"{same}, but a new rekordbox entry: set its cues there"
    if result == "shifted":
        return f"aligned by {ms} ms, cues stay"
    return CUE_TEXT.get(result, CUE_TEXT["unknown"])


EDIT_TONES = {"exact": "good", "shifted": "good", "different": "warn"}  # any other result: muted


def edit_words(alignment: Mapping | None) -> dict:
    """The Edit line of a parked better version (`Upgrade.edit_text`, `.edit_tone`), from what the two files measured
    as; None or a record without a result: not compared."""
    a = alignment or {}
    result = a.get("result") or "unknown"
    return {"edit_text": words.edit_text(result, a.get("offset_ms")), "edit_tone": EDIT_TONES.get(result, "muted")}


def source_url(source: str | None, source_id: str | None) -> str | None:
    if not source or not source_id:
        return None
    if source == "qobuz":
        return f"https://open.qobuz.com/track/{source_id}"
    if source == "youtube_music":
        return f"https://music.youtube.com/watch?v={source_id}"
    if source == "youtube":
        return f"https://www.youtube.com/watch?v={source_id}"
    return None  # SoundCloud ids are numbers, not part of a link


def own_page_dropped(url: str | None, link: dict | None) -> str | None:
    """The source's link, or None when it is the song's own page already shown as `track_link` (a YouTube Music
    playlist's own upload): the details never show the same link twice."""
    return None if url and link and link["url"] == url else url


def next_due(e: dict) -> str | None:
    """The day Discjockey looks on Qobuz again, without a clock: an ISO date (due on and after it), "next_sync" when
    it never looked yet, None when it never does. A library row carries it as `next_try` (the page words it against
    its own today); `next_check` words it against the API's."""
    if not e.get("in_playlists"):
        return None
    if e.get("file_gone"):  # Download again: the next sync downloads it (or puts its parked version in)
        return None if file_missing(e) and missing_rule.place_refused(e) else "next_sync"  # a held refusal: not by itself
    if e.get("upgrade") or e["status"] == "lossless":
        return None
    day = e.get("last_attempt") if e["status"] == "missing" else e.get("last_upgrade_check")
    if not day:
        return "next_sync"
    return (date.fromisoformat(day[:10]) + timedelta(days=WAIT_DAYS)).isoformat()


def next_check(e: dict, today: date) -> str | None:
    """When Discjockey looks on Qobuz again: an ISO date, "next_sync" when due, None when it never does."""
    due = next_due(e)
    return due if due in (None, "next_sync") or date.fromisoformat(due) > today else "next_sync"


def buy_links(artist: str, title: str) -> dict:
    q = quote_plus(f"{artist} {title}")
    return {"beatport": f"https://www.beatport.com/search?q={q}", "bandcamp": f"https://bandcamp.com/search?q={q}"}


# FORMAT_NAMES (a codec's name) and CONTAINER_NAMES (the container an extension names; .m4a is AAC or ALAC by its
# codec, file_format_line) live in models: the CDJ rule's words use them too
DOWNLOAD_BITS = 16  # audio.convert_to_aiff writes every download as pcm_s16be


def source_format_line(e: dict) -> str | None:
    """"Opus · 135 kbps", "FLAC": the format of what the download was made from (and its bitrate when lossy), None
    without a file. The SOURCE line of the details and the Now label of an upgrade card."""
    f = e.get("source_format")
    if e["status"] == "missing" or not f:
        return None
    name = "uncompressed PCM" if f.startswith("pcm_") else FORMAT_NAMES.get(f, f.upper())
    kbps = e.get("source_kbps") if e["status"] == "not_lossless" else None
    return f"{name} · {kbps} kbps" if kbps else name


def file_format_line(e: dict) -> str | None:
    """"AIFF · 16-bit", "WAV · 24-bit", "FLAC": what the file is. A download is always 16-bit AIFF (it is converted);
    a file of the user's own or a bought one names its container by its extension, plus the bit depth when its stored
    codec is a PCM one (`pcm_s24le`). None without a file."""
    if e["status"] == "missing" or not e.get("path"):
        return None
    ext = PurePosixPath(e["path"]).suffix.lower()
    codec = e.get("source_format") or ""
    if e.get("source") != "manual":
        return f"{CONTAINER_NAMES.get(ext, 'AIFF')} · {DOWNLOAD_BITS}-bit"
    if ext in (".m4a", ".mp4"):
        name = "ALAC" if codec == "alac" else "AAC"
    else:
        name = words.file_format(e["path"])
    if not name:
        return None
    bits = re.fullmatch(r"pcm_[suf](\d+)(?:le|be)?", codec)
    return f"{name} · {bits.group(1)}-bit" if bits else name


CUTOFF_FORMATS = {".flac": "FLAC", ".wav": "WAV", ".wave": "WAV", ".aif": "AIFF", ".aiff": "AIFF", ".aifc": "AIFF",
                  ".alac": "ALAC", ".caf": "CAF", ".wv": "WavPack", ".ape": "APE"}  # the lossless containers the page names


def cutoff(e: dict) -> dict | None:
    """The current file's cutoff as the details panel's stat card shows it: `value` (the number of kHz, None when the
    analysis found no edge) over `label` (where the highs end and what that means, for a fake lossless file with the
    format it really is). None for a lossless or missing file, and for one whose sound isn't checked yet (no cutoff to
    show; "no clear edge" would be a verdict)."""
    if e["status"] in ("lossless", "missing") or not sound_checked(e):
        return None
    value = _khz_number(e.get("cutoff_hz"))
    fake = e["status"] == "fake_lossless"
    inside = CUTOFF_FORMATS.get(PurePosixPath(e.get("path") or "").suffix.lower()) if fake else None
    return {"value": value, "label": cutoff_label(value, fake, inside)}


def cutoff_text(card: dict | None) -> str | None:
    """`cutoff` as one phrase ("16.0 kHz · where the highs end · …"); None without a card."""
    return cutoff_phrase(card["value"], card["label"]) if card else None


def free_downloads(e: dict) -> list[dict]:
    """The artists' free downloads found on SoundCloud (a gate page or SoundCloud's own button), while the track
    is not lossless, each with what it asks for and usually gives (`words.free_hint`)."""
    if e["status"] == "lossless":
        return []
    keys = ("url", "host", "direct", "title", "uploader")
    return [{**{k: f.get(k) for k in keys}, "hint_text": words.free_hint(bool(f.get("direct")))}
            for f in e.get("free_downloads") or [] if f.get("url")]


def link_finder(fetched: list) -> Callable[[str, dict], dict | None]:
    """track_link for many songs: the fetched tracks' links indexed once (in memory, from the last read; no call to a
    service), so a Library view with thousands of rows pays one pass over `fetched`, not one per row."""
    first: dict[str, tuple[int, str, str]] = {}  # key -> (order in playlist order, link, service), first one wins
    n = 0
    for fp in fetched:
        for t in fp.tracks:
            n += 1
            if t.link and t.key not in first:
                first[t.key] = (n, t.link, t.service)

    def find(track_id: str, e: dict) -> dict | None:
        ids = {track_id, *(e.get("aliases") or [])}
        hit = min((first[i] for i in ids if i in first), default=None)  # the earliest of the song's keys in the read
        link, service = (hit[1], hit[2]) if hit else (key_link(track_id), split_token(track_id)[0])
        return _page_link(link, service)
    return find


def _page_link(link: str | None, service: str) -> dict | None:
    """A song's page on its service (`TrackLink`), "Open in Qobuz"; None without a link."""
    return {"url": link, "label": f"Open in {PLAYLIST_SERVICES[service]}", "service": service} if link else None


def track_link(track_id: str, e: dict, fetched: list) -> dict | None:
    """{url, label, service} of the track's page on its service: the link of the first fetched track (playlist order)
    that is this song, else the link its key gives; None when neither has one. `service` is the playlist service the
    page belongs to (the hub's logo beside "Open in …" reads it, never the label's words)."""
    return link_finder(fetched)(track_id, e)


def upgrade_format(up: dict) -> str:
    """The parked version's quality in the words of the current file's `source_format_line`: "FLAC · lossless",
    "AAC · 256 kbps" (a better lossy stream), so the To-do panel's Now and New say the same kind of thing."""
    f = up.get("source_format") or "flac"
    name = "PCM" if f.startswith("pcm_") else FORMAT_NAMES.get(f, f.upper())
    if up.get("status", "lossless") == "lossless":
        return f"{name} · lossless"
    return f"{name} · {up['kbps']} kbps" if up.get("kbps") else name


UNKNOWN_REKORDBOX = RekordboxStatus("ready", False, None, None, None, None, None)
SAME_TRACK_FORMATS = ("in_place", "new_aiff")


def present_of(state: str) -> str:
    """The `eligible.Present` word for a `file_state` (views.file_state): `here`, `away` (its drive or watched folder
    isn't there) or `missing`."""
    return "here" if state == "here" else "missing" if state == "file_missing" else "away"


def same_track_reason(e: dict, rb: RekordboxStatus | None, present: str = "here") -> str | None:
    """Why Same track can't run for this entry now (an `eligible.REASONS` key), None when it can: the quick answer
    (`eligible.same_track_quick`) every screen and count uses. `rb` None: the library is taken as readable."""
    verdict = eligible.same_track_quick(e, rb or UNKNOWN_REKORDBOX, present)  # type: ignore[arg-type]
    return verdict.reason if isinstance(verdict, eligible.Skip) else None


def same_track_format_ok(e: dict, rb: RekordboxStatus | None) -> bool:
    """Whether the file's format can go through Same track at all (an AIFF always; any other format needs a rekordbox
    library Discjockey can open or none): the part of the answer the cue text depends on."""
    return swap_possible(e) or (rb or UNKNOWN_REKORDBOX).state != "unreadable"


def upgrade_status(up: dict, can_swap: bool) -> str:
    """The To-do row's short line for an upgrade: what is ready, and what replacing means for rekordbox (the panel
    says the rest). Same edit and Same track possible (stage B: any format): the cues can stay; same edit otherwise
    (rekordbox's library can't be opened): rekordbox gets a new track; a different edit or no measurement: says so."""
    what = "Lossless" if up.get("status", "lossless") == "lossless" else f"{up.get('kbps') or '?'} kbps"
    result = (up.get("alignment") or {}).get("result")
    if result in ("exact", "shifted"):
        how = "cues can stay" if can_swap else "new rekordbox track"
    else:
        how = "different edit" if result == "different" else "not compared"
    return f"{what} ready · {how}"


def check_status(check: dict | None) -> str:
    """The To-do row's short line for a rekordbox check (report.check_text is the long one, the panel's)."""
    c = check or {}
    reason = c.get("reason")
    if reason == "swapped":
        if c.get("reload_tag") is False:  # Discjockey wrote rekordbox's text (stage B)
            return "relocate, analyse again" if c.get("moved") else "analyse again"
        return "relocate, Reload Tag, analyse again" if c.get("moved") else "Reload Tag, analyse again"
    if reason == "repointed":
        return "analyse again" if c.get("rekordbox") else "a new AIFF, not in rekordbox"
    if reason == "placed_missing":  # a better version put in for a missing file (issue 43; report.placed_check_text)
        if c.get("repointed"):
            return ("better version in place: play it once" if c.get("aligned", True)
                    else "better version in place: check cues and grid")
        if c.get("match") in ("exact", "shifted"):
            return "better version in place, not in rekordbox"
        return "add as a new track, set the cues" if c.get("aligned", True) else "check cues and grid"
    if reason == "added_as_new":
        if c.get("match") in ("exact", "shifted") and c.get("relocate"):  # an old AIFF: Relocate takes the new file
            return "relocate, analyse again"
        return "add as a new track, set the cues" if c.get("match") in ("exact", "shifted") else "analyse, set the cues again"
    if reason == "wrong_song":
        return "now the right song: analyse again"
    if reason == "converted":  # Convert to AIFF (issue 33 stage D): rekordbox follows the new file by itself
        return "an AIFF now: nothing to redo" if c.get("rekordbox") else "an AIFF now, not in rekordbox"
    if reason == "renamed":
        return "clean name now"
    return "check it in rekordbox"


def check_view(check: dict | None, batch_size: int = 1, track_id: str | None = None, path: str | None = None,
               root: Path | None = None) -> dict:
    """RekordboxCheck as the To-do panel reads it: the step that left it and what the two files measured as (its
    numbered steps follow them), `aligned` (an added file: Discjockey rendered the new file lined up with rekordbox's
    timeline of the old one, so the old track's cues fit it to the sample; false for a swap and for records from before
    it), `relocate` (an added file: the old file is an AIFF, so rekordbox's Relocate takes the new file; false for any
    other old file and for records from before it), `text` the whole instruction (report.check_text), `old_path` where
    the old file (an added file) or the copy of the old audio (a swap) is now, from the undo record (null without one). Stage B adds `reload_tag` (a record
    without it still asks for Reload Tag: True), `batch` ({id, size}: the AIFF batch that left it and how many checks
    of that batch are open, null for a check of no batch) and `rekordbox` ({entries: how many rekordbox tracks were
    pointed at the new file or had their text written, kept: the fields left as the user edited them}, null when
    nothing was written in rekordbox). `in_rekordbox`: whether rekordbox has the check's track: what was written there,
    else a swap's track (a swap from before stage B left a check because rekordbox has it).

    Stage D (Convert, Give it its clean name): `old_path` is where the old file is now for a `converted` check too
    (Superseded/): the Convert's own undo record, which a Convert→Rename chain keeps nested in the rename's
    (`library.undo_chain`); a `renamed` check has no old file (the same file kept its audio, only its name changed), so
    `old_path` is null and `old_name` says the name it had (the file's base name), null for every other check.

    `person_steps` (the command line's, issue 39): the steps of its card (`check_card`), `{id, say, then}` each
    (`words.person_steps`); `track_id` is the track the check is on. Without a `track_id` there are none.

    `path` is the song's file as its record has it (the new file of an added one; `root`: the music folder, for the
    absolute path the person's steps name); `file_name` is its name, null without a file. `rekordbox_text`:
    `words.rekordbox_note`."""
    c = check or {}
    undo = c.get("undo") or {}
    rb = c.get("rekordbox")
    converts = [u for u in undo_chain(undo) if u.get("kind") == "convert"]
    if converts:
        old_path = converts[-1].get("old")
    else:
        old_path = None if undo.get("kind") == "rename" else undo.get("old")
    old_name = PurePosixPath(undo["old"]).name if c.get("reason") == "renamed" and undo.get("old") else None
    written = {"entries": len(rb.get("entries") or []), "kept": list(rb.get("kept") or [])} if rb else None
    in_rekordbox = written["entries"] > 0 if written else c.get("reason") == "swapped"
    view = {"reason": c.get("reason"), "since": c.get("since"), "match": c.get("match"),
            "offset_ms": c.get("offset_ms"), "moved": bool(c.get("moved")), "aligned": bool(c.get("aligned")),
            "relocate": c.get("relocate") is True,
            "reload_tag": c.get("reload_tag", True) is not False,
            "batch": {"id": c["batch"], "size": batch_size} if c.get("batch") else None,
            "rekordbox": written,
            "in_rekordbox": in_rekordbox,
            "rekordbox_text": words.rekordbox_note({"reason": c.get("reason"), "rekordbox": written,
                                                    "in_rekordbox": in_rekordbox}),
            "file_name": PurePosixPath(path).name if path else None,
            "text": check_text(c),
            "old_path": old_path, "old_name": old_name,
            "undo_text": words.undo_text(c.get("reason"))}
    # the steps follow the card, which reads the view as built
    view["person_steps"] = person_steps(track_id, view, _absolute(root, path)) if track_id else []
    return view


def undo_facts(key: str, undoable: bool, view: Mapping) -> dict:
    """What the Done and Undo buttons (`actions.check_buttons`) and Undo's question read of the song `key`: `{key,
    can_undo, reason, in_rekordbox}`. `view`: its check as `check_view` built it (`check_view(None)` for a song without
    one: `reason` null)."""
    return {"key": key, "can_undo": undoable, "reason": view["reason"], "in_rekordbox": view["in_rekordbox"]}


def upgrade_undo_confirm(checks: Sequence[Mapping]) -> dict:
    """Undo's question over the songs that will be undone (`undo_facts` of each, at least one): one song's own words, or
    the count of several."""
    if len(checks) == 1:
        reason = checks[0]["reason"]
        return {"title": words.undo_title(reason), "body": words.undo_body(reason, checks[0]["in_rekordbox"]),
                "confirm_label": words.undo_text(reason), "tone": "primary"}
    title, body = words.undo_many_question([c["reason"] for c in checks])
    return {"title": title, "body": body, "confirm_label": words.undo_many_label(len(checks)), "tone": "primary"}


def discard_confirm(n: int) -> dict:
    """Discard's question over the `n` songs whose new version will be deleted (at least one)."""
    return {"title": words.discard_title(n), "body": words.discard_body(n),
            "confirm_label": words.DISCARD_CONFIRM_LABEL, "tone": "danger"}


# Auto-upgrade's marks on a parked upgrade (plan stage C §3, §4): To-do's row detail and the panel's facts
def auto_refused_view(up: dict | None) -> dict | None:
    """The phase's refusal recorded on a parked upgrade, as `{reason, message, at}`; None without one, or when the
    record isn't one the phase writes (an unknown reason or no words)."""
    record = (up or {}).get("auto_refused")
    if not isinstance(record, dict) or not record.get("message"):
        return None
    said = eligible.REASONS.get(record.get("reason"))
    if said is None or said.at_sync is None:  # not a reason the phase records
        return None
    return {"reason": record["reason"], "message": record["message"], "at": record.get("at")}


def auto_waits_mark(up: dict | None, auto_on: bool, same_track: str | None) -> bool:
    """Whether the upgrade waits for rekordbox to be closed (the phase met it open): the mark is there, the switch is
    on, and Same track could run (`same_track` the quick answer, None when it can). The mark outlives a switch turned
    off or a file that changed since, so it is shown only while it is true."""
    return bool(auto_on and (up or {}).get("auto_waits") and same_track is None)


def upgrade_detail(e: dict, rb: RekordboxStatus | None, auto_on: bool, same_track: str | None) -> str:
    """An Upgrade ready row's short line: waiting for rekordbox, else a refusal of the sync's phase that still applies,
    else `upgrade_status`. A refusal still applies while Same track could run (the phase tried and met something the
    quick answer can't know) or the quick answer is the refusal's own reason (`needs_choice`: the files couldn't be
    compared), unless a measurement since then says "a different edit"."""
    up = e["upgrade"]
    if auto_waits_mark(up, auto_on, same_track):
        return words.WAITS_FOR_REKORDBOX
    refused = auto_refused_view(up)
    if refused is not None:
        measured_different = (up.get("alignment") or {}).get("result") == "different"
        if same_track is None or (same_track == refused["reason"] and not measured_different):
            return words.sync_refused_text(refused["reason"])
    return upgrade_status(up, same_track_format_ok(e, rb))


def upgrade_block(up: dict | None, media: Url | None, track_id: str, e: dict,
                  rb: RekordboxStatus | None = None, present: str = "here", auto_on: bool = True) -> dict | None:
    """The parked version as the panel reads it. `swap_possible` is "Same track is possible" (the quick answer for
    this file, `same_track_reason`; `why_not` is its reason key, null when it is), `swap_how` how it would go
    (`in_place`: an AIFF takes the audio; `new_aiff`: a new AIFF with a clean name, rekordbox's track pointed at it),
    `rekordbox` the cached library state. Stage C: `auto_waits` that the sync met rekordbox open for it (only while
    `auto_on`, the switch, and Same track is possible), `auto_refused` the sync's refusal recorded on it (`{reason,
    message, at}` or null; shown whatever the switch says, but not while it waits: waiting is said first, as the row's
    `detail` does)."""
    if not up:
        return None
    from . import actions  # at call time: actions imports catalog, which imports this module
    alignment = up.get("alignment") or {"result": "unknown"}
    why_not = same_track_reason(e, rb, present)
    waits = auto_waits_mark(up, auto_on, why_not)
    block = {"file": up["file"], "source": up["source"], "source_name": words.SHORT_SOURCE.get(up["source"]),
             "source_id": up.get("source_id"), "found": up.get("found"),
             "what": upgrade_name(up),
             "quality_line": quality_line(up["source"], up.get("source_format") or "flac", up.get("status", "lossless"),
                                          up.get("cutoff_hz"), up.get("kbps")),
             "format_line": upgrade_format(up),
             "alignment": alignment, "cue_text": cue_text(alignment, same_track_format_ok(e, rb)),
             **edit_words(alignment),
             "swap_safe": alignment.get("result") in ("exact", "shifted"),
             "swap_possible": why_not is None,
             "swap_how": "in_place" if swap_possible(e) else "new_aiff",
             "why_not": why_not,
             "rekordbox": {"state": (rb or UNKNOWN_REKORDBOX).state, "running": (rb or UNKNOWN_REKORDBOX).running},
             "auto_refused": None if waits else auto_refused_view(up), "auto_waits": waits,
             "audio_url": media(track_id, {**e, "path": up["file"]}) if media else None}
    block["discard"] = actions.discard_button([track_id])
    block["ways"] = upgrade_ways(block, track_id)
    return block


def aiff_card(aiff: Mapping | None, rb_state: str, running: bool) -> dict | None:
    """`track().aiff` (`TrackAiff`): `aiff_plan.file_answer`'s dict with what the card says of it, `rows`, `outcomes`
    and `lossy_text`; None without an answer. `rb_state` / `running`: rekordbox's cached state. Only a Convert that can
    run promises something or warns of its cost; none of it decides what runs (`actions.track_actions` does)."""
    if aiff is None:
        return None
    runs = aiff["action"] == "convert" and not aiff["why_not"]
    outcomes = []
    if runs and rb_state == "ready":  # without a rekordbox library to open there is no track to promise anything of
        outcomes = [("kept", words.KEEPS_EVERYTHING), ("file", words.BECOMES_AIFF),
                    *([("step", words.QUIT_FIRST)] if running else [])]
    return {**aiff, "rows": _aiff_rows(aiff), "outcomes": [{"tone": tone, "text": text} for tone, text in outcomes],
            "lossy_text": words.AIFF_LOSSY if runs and aiff["lossy"] else None}


def _aiff_rows(aiff: Mapping) -> list[dict]:
    """The rows of `aiff_card` (`AiffRow`): the step's own for a blocked one too, the format alone without a step."""
    def row(label: str, text: str | None = None, file_name: str | None = None, new_name: str | None = None) -> dict:
        return {"label": label, "text": text, "file_name": file_name, "new_name": new_name}

    now = [row(words.AIFF_NOW, aiff["from"])] if aiff["from"] else []
    if aiff["action"] is None:
        return now
    new_name = None if aiff["new_name"] == aiff["name_now"] else aiff["new_name"]
    name = row(words.AIFF_NAME, file_name=aiff["name_now"], new_name=new_name)
    if aiff["action"] == "rename":
        return [name]
    return [*now, row(words.AIFF_BECOMES, aiff["to"]), name,
            row(words.AIFF_SPACE, words.aiff_space_text(aiff["bytes"]))]


def aiff_plan_words(plan: Mapping, origin: str = "library", only: str | None = None) -> dict:
    """`aiff_plan().plan` (`AiffPlan`): `aiff_plan.AiffPlan.to_dict()` with what its panel says over it, what it
    promises and the button that runs it: `title_text`, `sub_text`, `empty_text` (no file to change and none left out),
    `left_text` (the title of the files left as they are: a selection's `skipped`, a view's or the CDJ group's
    `waiting`, one of the two is empty), `format_text`, `outcomes` and `lossy_text` (each only where it holds: a plan of
    clean names converts nothing), `space` with its words per drive, `run` and `blocked_tone`. `origin` is where the
    panel was opened from (`"library"` or `"todo"`, words only), `only` the plan's."""
    from . import actions  # at call time: actions imports catalog, which imports this module
    scope, total = plan["scope"], plan["total"]
    waiting = sum(w["n"] for w in plan["waiting"])
    left = len(plan["skipped"]) + waiting
    run = actions.plan_run(plan, origin, only)
    block = actions.plan_block(plan) if run else None
    converts = sum(i["action"] == "convert" for i in plan["items"])
    outcomes = []
    if plan["rekordbox"]["needs_closed"]:  # rekordbox holds one of the files
        outcomes.append(("kept", words.aiff_keeps_text(total)))
    if converts and plan["superseded_bytes"]:  # a Rename keeps its file
        outcomes.append(("file", words.aiff_originals_text(converts, plan["superseded_bytes"])))
    return {**plan,
            "title_text": words.aiff_plan_title(scope, waiting, total, origin),
            "sub_text": words.aiff_plan_sub(scope, total),
            "empty_text": None if total or left else words.aiff_empty_text(scope["kind"], only),
            "left_text": words.aiff_left_title(left),
            "format_text": words.aiff_format_text(converts),
            "outcomes": [{"tone": tone, "text": text} for tone, text in outcomes],
            "lossy_text": words.aiff_plan_lossy(plan["lossy"]),
            "space": [{**s, "needs_text": words.aiff_needs(s), "free_text": words.aiff_free(s)} for s in plan["space"]],
            "run": run,
            "blocked_tone": block[1] if block else None}


def upgrade_ways(up: Mapping, key: str) -> dict:
    """The "In rekordbox" card (`UpgradeWays`) of the upgrade block `up` of the song `key`, and each way's button. Same
    track runs when the files measure as the same edit and it is possible: an AIFF takes the audio in place (`swap_how`
    `in_place`), any other file becomes a new AIFF rekordbox's track is pointed at (`new_aiff`). Without rekordbox on
    this Mac there is no track to keep: such a `new_aiff` upgrade offers no choice, only Same track's clean AIFF."""
    from . import actions  # at call time: actions imports catalog, which imports this module
    alignment = up["alignment"]
    result = alignment["result"]
    fits = result in ("exact", "shifted")
    new_aiff = up["swap_how"] == "new_aiff"
    moved = words.whole_ms(alignment.get("offset_ms"))  # an offset under half a ms is no offset
    shifted = [("kept", words.moved_text(moved))] if result == "shifted" and moved else []
    same = ([("kept", words.KEEPS_EVERYTHING), *shifted, ("file", words.BECOMES_AIFF), ("step", words.QUIT_REKORDBOX)]
            if new_aiff else [("kept", words.KEEPS_CUES), *shifted])
    if fits:
        cues = ("step", words.CUES_LAND) if new_aiff else ("kept", words.CUES_FIT)
    else:
        cues = ("step", words.CUES_DIFFERENT_EDIT if result == "different" else words.CUES_UNSURE)
    added = [("step", words.NEW_REKORDBOX_TRACK), cues]

    state = up["rekordbox"]["state"]
    swap = up["swap_safe"] and up["swap_possible"]
    reason = tip = None
    if swap and new_aiff and state == "none":
        offered = [("same_track", [("file", words.BECOMES_AIFF)])]
        reason = words.NO_REKORDBOX
    elif swap:
        offered = [("same_track", same), ("new_track", added)]
        tip = words.QUIT_REKORDBOX if not new_aiff and state == "ready" else None
    else:
        offered = [("new_track", added)]
        reason = words.same_track_reason_text(up["why_not"], result)

    lossless = up["what"] == LOSSLESS_VERSION
    options = [_way_option(way, words.way_label(way, None),
                           words.SAME_TRACK_SUMMARY if way == "same_track" else words.new_track_summary(fits, new_aiff),
                           lines, recommended=way == "same_track" and len(offered) == 2,
                           button=actions.upgrade_button(way, [key], words.replace_label(lossless)))
               for way, lines in offered]
    return {"choice": len(offered) == 2, "way": offered[0][0], "options": options,
            "title_text": words.THE_NEW_FILE if reason == words.NO_REKORDBOX else words.IN_REKORDBOX,
            "reason_text": reason, "tip_text": tip}


def _way_option(way: str, label: str, summary: str, lines: Sequence[tuple[str, str]], *, recommended: bool,
                button: dict) -> dict:
    """One way of the card (`UpgradeWay`)."""
    return {"way": way, "label": label, "summary_text": summary,
            "outcomes": [{"tone": tone, "text": text} for tone, text in lines], "recommended": recommended,
            "button": button}


def _new_aiff(row: Mapping) -> bool:
    """Whether Same track can replace the song of a selection row and makes a new AIFF for it (`swap_how` `new_aiff`)."""
    return row["same_track"] is None and not row["aiff"]


def selection_ways(rows: Sequence[Mapping], rekordbox_state: str) -> dict:
    """The "In rekordbox" card (`UpgradeWays`) for several upgrades, a row per song (`batches.selection_rows`). Same
    track runs for the songs it can replace, New track for every song with a parked version and its file there; with
    none for Same track there is no choice. Each button names the songs its way replaces; one with none is blocked and
    names them all, which answers each as it stands. `rekordbox_state` is `RekordboxStatus.state`: without rekordbox on
    this Mac (`none`) there is no track to keep, as on one song's card (`upgrade_ways`). So when every song that can go
    would become a new AIFF by Same track, there is no choice; with others among them, Same track promises only what
    holds for them: the AIFFs keep their cues, the rest become AIFF files."""
    from . import actions  # at call time: actions imports catalog, which imports this module
    same = [r for r in rows if r["same_track"] is None]
    added = [r for r in rows if r["new_track"] is None]
    needs = sum(r["same_track"] == "needs_choice" for r in rows)
    new_aiffs = sum(_new_aiff(r) for r in rows)
    no_rekordbox = rekordbox_state == "none"
    clean_only = no_rekordbox and bool(same) and all(map(_new_aiff, added))

    if clean_only:
        offered, reason = [], words.NO_REKORDBOX if len(same) == 1 else words.NO_REKORDBOX_MANY
        title = words.THE_NEW_FILE if len(same) == 1 else words.THE_NEW_FILES
    else:
        fresh = [("step", words.NEW_REKORDBOX_TRACKS),
                 ("step", words.may_differ_text(needs) if needs else words.CUES_LAND)]
        offered = [("new_track", added, words.CUES_MAY_NEED_SETTING if needs else words.new_track_summary(True, True),
                    fresh)]
        reason, title = None, words.IN_REKORDBOX
    if same:
        kept = len(same) - new_aiffs  # the files that stay the same AIFF; the rest become new ones
        if no_rekordbox:  # no track, playlists or history, and no rekordbox to quit
            outcomes = [("kept", words.keeps_cues_text(kept))] if kept else []
            if new_aiffs:
                outcomes.append(("file", words.FILES_BECOME_AIFF if kept else words.become_aiff_text(new_aiffs)))
        else:
            converts = [("file", words.FILES_BECOME_AIFF)] if new_aiffs else []
            outcomes = [("kept", words.keeps_text(len(same))), *converts, ("step", words.QUIT_REKORDBOX)]
        offered.insert(0, ("same_track", same, words.SAME_TRACK_SUMMARY, outcomes))
    else:
        reason = words.SAME_EDIT_NEEDED if needs and needs == len(rows) else words.NONE_SAME_TRACK
    options = []
    for way, going, summary, lines in offered:
        button = actions.upgrade_button(
            way, [r["key"] for r in going or rows], words.replace_label(all(r["lossless"] for r in going), len(going)),
            None if going else words.NONE_THIS_WAY)
        options.append(_way_option(way, words.way_label(way, len(going)), summary, lines,
                                   recommended=way == "same_track" and len(offered) == 2, button=button))
    return {"choice": len(offered) == 2, "way": offered[0][0], "options": options, "title_text": title,
            "reason_text": reason, "tip_text": None}


def selection_before(rows: Sequence[Mapping], rekordbox_state: str) -> str | None:
    """What Same track does for the selected songs and what stays (`words.before_text`); `rekordbox_state` as
    `selection_ways` reads it."""
    keeps = sum(r["same_track"] is None for r in rows)
    needs = sum(r["same_track"] == "needs_choice" for r in rows)
    new_files = rekordbox_state == "none" and any(map(_new_aiff, rows))
    return words.before_text(keeps, needs, len(rows) - keeps - needs, cues=not new_files)


def file_state(e: dict, away: Mapping[str, str] | None = None, exists: bool = True) -> str:
    """Why the file of entry `e` is or is not there to play and act on right now:
    "offline" (its drive is not connected), "folder_missing" (its watched folder is not found: moved, renamed or
    deleted), "file_missing" (its folder is there, the file's path is not: it went since the last scan) or "here".
    `away`: import-folder root -> why it is not there now ("unmounted" | "missing", scanner.away_reason), as the api
    checks them live: an unplugged drive counts before any scan noticed. A row that says it was away at the last scan
    (`online`) stays "offline" while no root says otherwise. `exists`: whether the file is at its path (the api asks
    for the one track it builds the detail for). Entries without the keys (the old records) are there, and a track
    without a file has nothing to be away. A row whose file waits as missing (`models.file_missing`: the stored mark of
    the last scan, no disk check) is "file_missing" too, after the offline checks: an away drive can't tell."""
    path = e.get("path")
    if not path:
        return "here"
    inside = [r for r in (away or ()) if path == r or path.startswith(r.rstrip("/") + "/")]
    if inside:  # the innermost watched folder holding it decides
        return "offline" if away[max(inside, key=len)] == "unmounted" else "folder_missing"
    if not e.get("online", True):
        return "offline"
    return "file_missing" if file_missing(e) or not exists else "here"


def row_file_state(e: dict | None, away: Mapping[str, str] | None = None) -> str:
    """A To-do item's `file_state`, as a Library row has it: file_state of the file it is about, "no_file" when the
    song has none (Not found)."""
    return file_state(e, away) if e is not None and e.get("path") else "no_file"


# What a Library row's right-click offers to get rid of the song (issue 51, plan D14): the action and its menu label.
REMOVAL_LABELS = {"dont_want": missing_rule.action_label(missing_rule.DONT_WANT), "trash": trash_rule.MENU_LABEL,
                  "never": "Never download"}


def removal_of(key: str, e: dict | None, away: Mapping[str, str] | None, in_plan: Collection[str]) -> dict | None:
    """The row's `removal` (`{action, label}` or None), decided from what the row itself knows (no disk look):
    - a song with a file: what `trash.why_not` says of that file as the row's `file_state` has it. It is `trash` ("Move to
      Trash…") when the file is here, also with an open rekordbox check (the preview says why it can't run now, so the
      item doesn't come and go with the check); `dont_want` ("Don't want it…") when the file waits as missing (`not_here`);
      None when its drive isn't connected or its folder isn't found (nothing to do until it is back).
    - a playlist song with no file (Waiting, NOT FOUND): `never` ("Never download": it asks nothing and is undone on the
      Sync page), only while the sync plan holds the song (`in_plan`: `never_download` refuses a song the plan lacks, a
      NOT FOUND song that is not due for another look may be such a song), else None."""
    if e is None or not e.get("path"):
        return {"action": "never", "label": REMOVAL_LABELS["never"]} if key in in_plan else None
    reason = trash_rule.why_not(e, away or {}, True)
    action = "dont_want" if reason == "not_here" else "trash" if reason in (None, "check_open") else None
    return {"action": action, "label": REMOVAL_LABELS[action]} if action else None


def file_online(e: dict, away: Mapping[str, str] | None = None) -> bool:
    """Whether the file of entry `e` is in a watched folder that is there (file_state without the file check)."""
    return file_state(e, away) == "here"


def candidate_words(row: Mapping) -> dict:
    """What a version of "Wrong song?" offers and says, from the row as built (`api.candidate_row`). A tone is the
    engine's own answer (`length_ok`, `matches`), never a limit on the score; a fact that isn't known has none."""
    def tone(ok: bool, known: object) -> str | None:
        return None if known is None else "good" if ok else "warn"

    return {"length_tone": tone(row["length_ok"], row["length_diff_s"]),
            "match_tone": tone(row["matches"], row["score"]),
            "can_use": not (row["current"] or row["rejected"]),
            "no_preview_text": words.no_preview_text(row["source"]),
            "line_text": words.version_line(row["artist"], row["current"], row["rejected"])}


def bought_name(e: Mapping) -> str:
    """Where a file the user buys for the song is filed, as a WAV: where `ops.bought_dest` puts it, beside the
    current file or, without one, in the song's folder."""
    name = f"{expected_stem(e['artist'], e['title'])}.wav"
    return str(PurePosixPath(replacement_dir(e, "lossless")) / name)


def bought_name_text(e: Mapping) -> str:
    """`bought_name` as the drop zone words it: its folder as the app words folders (`place`), without ".wav"."""
    target = PurePosixPath(bought_name(e))
    return bought_target(place(str(target.parent)), target.stem)


def track_detail(track_id: str, e: dict, fetched: list, today: date, cover: Url | None = None,
                 media: Url | None = None, away: Mapping[str, str] | None = None, exists: bool = True,
                 place: str | None = None, rb: RekordboxStatus | None = None, auto_on: bool = True,
                 stored: Mapping | None = None, where: Callable[[str], str] | None = None,
                 held: Collection[str] = (), playlists: list[str] | None = None,
                 switched_off: Collection[str] = ()) -> dict:
    """`rb`: rekordbox's cached state (HubApi._rekordbox_status; None: taken as readable), for the upgrade block's
    Same track answer. `auto_on`: Settings' Auto-upgrade switch (the block's `auto_waits` shows only while it is on).
    `away`, `exists`: see file_state (HubApi._away_roots; whether the file is at its path). Whatever the state but
    "here", there is no `audio_url`: nothing to play. `stored` (the state), `where` (Sites.place): the song's waiting
    file as `missing` (issue 43, `missing.detail_view`; null when its file isn't marked missing). `place`: where the
    file sits (Sites.place, D11), the same words
    as the Folder column; None for a track without a file. `held`: the songs with an open "same song" question
    (`held_songs`), for `in_todo`, as on a Library row. `playlists`: the playlists that hold the song
    (`song_playlists`), `switched_off` the names of the switched-off ones (`switched_off_names`). `fetched`: the last
    read's playlists, for `track_link`. The words of the panel come from `track_words`.

    A song without a file that has a row (a playlist holds it, and it isn't on Never download) carries that row's
    `wait_mark`: it heads the panel instead of the quality badge, which says NOT FOUND for every song without a file."""
    state = file_state(e, away, exists) if e.get("path") else "no_file"  # a song without a file is not "here"
    downloaded = e["status"] != "missing" and e.get("source")
    link = track_link(track_id, e, fetched)
    card = cutoff(e)
    today_iso = today.isoformat()
    never = (stored or {}).get("never") or {}
    wait = None
    if not has_file(e) and e.get("in_playlists", True) and track_id not in never:
        wait = wait_of(track_id, e, held)
    off = bool(playlists) and all(p in switched_off for p in playlists)  # a song one switched-on playlist holds waits
    said = row_wait({"wait": wait, "next_try": next_due(e) if wait == "not_found" else None,
                     "hidden": bool(e.get("hidden"))}, off, today_iso, track_id in held)
    due = None if wait == "waiting" else next_check(e, today)  # a song that waits is not looked for: the sync gets it
    out = {**track_row(track_id, e, cover), "sound_checked": sound_checked(e), "isrc": e.get("isrc"),
           "file_state": state, "wait_mark": said["wait_mark"], "place": place, "cutoff": card,
           "cutoff_text": cutoff_text(card),
           "playlists": playlists, "in_playlist_count": len(playlists) if playlists is not None else None,
           "quality_line": quality_line(e["source"], e.get("source_format") or "?", e["status"], e.get("cutoff_hz"),
                                        e.get("source_kbps"), own=is_own_file(e),
                                        checked=sound_checked(e)) if downloaded else None,
           "format_line": file_format_line(e) if downloaded else None,
           "source_format_line": source_format_line(e) if downloaded and e["source"] != "manual" else None,
           "source_how": e.get("source_how") if downloaded else None,
           "source_full": ((OWN_FILE if is_own_file(e) else "bought" if e["source"] == "manual"
                            else SOURCE_NAMES.get(e["source"])) if downloaded else None),
           "source_url": own_page_dropped(source_url(e.get("source"), e.get("source_id")), link),
           "track_link": link,
           "next_qobuz_check": due, "next_qobuz_check_text": next_try_text(due, today_iso),
           "rejected_sources": list(e.get("rejected_sources") or []),
           "buy_links": buy_links(e["artist"], e["title"]), "free_downloads": free_downloads(e),
           "bought_name": bought_name(e), "bought_name_text": bought_name_text(e),
           "audio_url": media(track_id, e) if media and e.get("path") and state == "here" else None,
           "upgrade": upgrade_block(e.get("upgrade"), media, track_id, e, rb, present_of(state), auto_on),
           "missing": missing_rule.detail_view(track_id, e, stored or {}, where, today)}
    return {**out, "in_todo": in_todo(track_id, e, held, never), **track_words(out)}


def track_words(track: Mapping) -> dict:
    """The words of the details panel, from the facts of a `track` answer (`path`, `place`, `playlists`, `source_url`,
    `source_how`, `quality`, `quality_label`, `sound_checked`, `file_state`): each is null when its fact is, or says
    nothing."""
    path, playlists = track["path"], track["playlists"]
    return {"place_text": in_place(track["place"]),
            "playlists_text": names_text(playlists) if playlists is not None else None,
            "file_name": PurePosixPath(path).name if path else None,
            "source_url_text": short_url(track["source_url"]),
            "source_how_text": source_how_text(track["source_how"]),
            "quality_text": quality_text(track["quality"], track["quality_label"], track["sound_checked"]),
            "file_state_text": file_state_text(track["file_state"])}


# --- library ---

SORTS = {"title": lambda r: fold(r["title"]), "artist": lambda r: (fold(r["artist"]), fold(r["title"])),
         "length": lambda r: r["duration_s"], "source": lambda r: r["source_name"] or "",
         # files whose sound isn't checked yet have no real quality: they sort after every checked one
         "quality": lambda r: QUALITIES.index(r["quality"]) if r["sound_checked"] else len(QUALITIES),
         "added": lambda r: r["added"] or "",
         # a playlist's own order; a row without a place in it (a file the playlist doesn't hold) goes last, those by
         # artist, then title
         "order": lambda r: (r["position"] is None, r["position"] or 0, fold(r["artist"]), fold(r["title"])),
         # tracks in no playlist sit in their folder on disk, but read as "Not in a playlist": they sort last
         # (the user's own songs, from the import, have no folder: "")
         "folder": lambda r: (not r["in_playlists"], fold(r["folder"]), fold(r["artist"]), fold(r["title"]))}


def sort_rows(rows: list[dict], order: str, reverse: bool) -> None:
    """Sorts `rows` in place by the SORTS key `order`. By length, a row with no length (0: not on the file and not in
    the playlist) goes last either way, never first because it counts as the shortest."""
    key = SORTS.get(order, SORTS["artist"])
    if order != "length":
        rows.sort(key=key, reverse=reverse)
        return
    known = sorted((r for r in rows if r["duration_s"] > 0), key=key, reverse=reverse)
    rows[:] = known + [r for r in rows if r["duration_s"] <= 0]


LIBRARY_FILTERS = ("all", "lossless", "good_lossy", "weak", "fake", "upgrade_ready")


def _matches(row: dict, filt: str) -> bool:
    """A quality filter (and its chip) never holds a file whose sound isn't checked yet: only All does."""
    if filt == "all":
        return True
    return row["upgrade_ready"] if filt == "upgrade_ready" else row["sound_checked"] and row["quality"] == filt


LIBRARY_VIEWS = ("all", "unlisted", "playlist", "folder")


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _resolver(state: dict) -> Callable[[str], str]:
    """A fetched token -> the song it names: a song's key, else the alias a later relink added, else the Never download
    entry of a forgotten song that lists the token (issue 51 D4: no record holds it any more; `planner.never_tokens`,
    which the planner's `_resolve` seeds the same way); a token no song has stays as it is (D2)."""
    by_token = {key: key for key in state["tracks"]}
    for key, e in state["tracks"].items():
        for alias in e.get("aliases") or []:
            by_token.setdefault(alias, key)
    for token, never_key in never_tokens(state["tracks"], state.get("never")).items():
        by_token.setdefault(token, never_key)
    return lambda token: by_token.get(token, token)


def _holders(lines: Sequence[pf.Row], records: Mapping[str, PlaylistRecord],
             resolve: Callable[[str], str]) -> dict[str, list[str]]:
    """Song key (or the token no song has) -> the names of the playlists whose read holds it, in playlists.txt order
    (a switched-off playlist keeps its record; a name used by two lines counts once)."""
    out: dict[str, list[str]] = {}
    for r in lines:
        record = records.get(r.ref)
        for t in record.tracks if record else ():
            names = out.setdefault(resolve(t.token), [])
            if r.folder not in names:
                names.append(r.folder)
    return out


def song_playlists(track_id: str, state: dict, lines: Sequence[pf.Row],
                   records: Mapping[str, PlaylistRecord]) -> list[str] | None:
    """The playlists that hold the song, as its Library row names them (`_holders`, switched-off ones too); None while
    no playlist was read."""
    if not any(r.ref in records for r in lines):
        return None
    return _holders(lines, records, _resolver(state)).get(track_id, [])


@dataclass(frozen=True)
class Sites:
    """Where the files sit, in the words of the Folder / Subfolder columns (plan library stage 5, D8, D11, D12). Paths
    are NFC. `names`: a Library folder's folded name -> the playlist line's spelling; `roots`: each watched import
    folder -> its name; `crates`: each crate -> (its watched folder's name, its label); `crate_counts`: each watched
    folder -> how many crates lie under it."""
    names: Mapping[str, str]
    roots: Mapping[str, str]
    crates: Mapping[str, tuple[str, str]]
    crate_counts: Mapping[str, int]

    def library_folder(self, path: str) -> str | None:
        """The Library folder a file sits in (its directory's name as the disk spells it, `not_lossless/` included),
        None for a file elsewhere."""
        parts = PurePosixPath(_nfc(path)).parts
        return parts[1] if len(parts) > 2 and parts[0] == "Library" else None

    def place(self, path: str) -> str:
        """The physical folder of the file at `path`: a playlist's or Library folder's name ("Techno 2019"), for an
        import file its watched folder and crate ("Rekordbox Library › Hardtechno › 2019"; no wrapper folders, a file
        in the watched folder itself says just its name). `not_lossless/` is part of its Library folder."""
        p = PurePosixPath(_nfc(path))
        if (own := self.library_folder(path)) is not None:
            return self.names.get(fold(own), own)
        folder = str(p.parent)
        if folder in self.crates:
            root, label = self.crates[folder]
            return f"{root} › {label}"
        return self.roots.get(folder) or p.parent.name or folder


def sites(state: dict, lines: Sequence[pf.Row], watched: Iterable[WatchedFolder]) -> Sites:
    """The `Sites` of the files with a file now. `watched`: db.watched_folders (the Library among them is left out)."""
    imports = [str(f.path) for f in watched if f.kind == "import"]
    found = crates([e["path"] for e in tracks_with_file(state)], imports, {})
    roots = {_nfc(w): PurePosixPath(w).name or w for w in imports}
    return Sites({fold(r.folder): r.folder for r in lines}, roots,
                 {_nfc(c["path"]): (roots[_nfc(w)], c["label"]) for w, f in found.items() for c in f["crates"]},
                 {_nfc(w): f["crate_count"] for w, f in found.items()})


def _folder_state(away: Mapping[str, str] | None, path: str) -> str:
    """"here", "offline" or "folder_missing" for the folder at `path` (NFC): the innermost away import folder holding it
    decides (as file_state does for a file)."""
    norm = {_nfc(r).rstrip("/"): why for r, why in (away or {}).items()}
    inside = [r for r in norm if path == r or path.startswith(r + "/")]
    return FOLDER_STATE.get(norm[max(inside, key=len)], "here") if inside else "here"


class _Listing(NamedTuple):
    """What one library view lists (the helpers of `library`): the rows, and the words and flags the view carries."""
    rows: list
    subtitle: Callable[[str], list[str]]
    also: list | None = None
    songs: dict | None = None
    read_at: str | None = None
    title: str = ""
    folder_kind: str | None = None
    gone: bool = False
    crates_below: int = 0  # a watched folder's view: how many folders with music lie inside it, the hidden ones too


def library_target(view: str, key: str | None, playlists: Iterable[str], library_folders: Iterable[str]) -> dict:
    """The view and key a Library request is answered with (`playlists`: the folder names of the playlists.txt lines;
    `library_folders`: those of Library/ that hold files, repeats and all, read only for a name no line has). A playlist is named ignoring case and Unicode form, and a line
    wins over a folder of the same name; a name no line has but a Library folder does (a link to a folder no playlist
    uses) is that folder; any other name stays a playlist, which is then `gone`. A folder's key is its path as stored
    (NFC, no trailing slash), so it equals the sidebar's `path`; the other views have none."""
    if view == "folder":
        return {"view": view, "key": _nfc(key or "").rstrip("/")}
    if view != "playlist":
        return {"view": view, "key": None}
    name = fold(key or "")
    if (line := next((p for p in playlists if fold(p) == name), None)) is not None:
        return {"view": view, "key": line}
    own = sorted((n for n in library_folders if fold(n) == name), key=lambda n: (fold(n), n))
    return {"view": "folder", "key": f"Library/{own[0]}"} if own else {"view": view, "key": key}


def wait_mark(wait: str | None, off: bool, next_try: str | None, hidden: bool, today: str) -> dict | None:
    """The Quality column of a row without a file (`wait`, None for a row with one; `off`: its playlist is switched
    off): a red badge for a song nothing usable was found for, else a quiet word, each with its tooltip."""
    if wait is None:
        return None
    return {"tone": "missing" if wait == "not_found" else "quiet", "text": wait_text(wait, off),
            "tip_text": wait_tip(wait, off, next_try, hidden, today)}


def wait_of(k: str, e: dict | None, held: Collection[str]) -> str:
    """What a song without a file waits as, the `wait` of its Library row and of its details: "not_found" when nothing
    usable was found, else "waiting" (never tried, tried again, or held by an open "same song" question, `held`:
    `held_songs`, so it isn't looked for, whatever the last look found). `e` None: no record of the song yet."""
    return "not_found" if e is not None and k not in held and _group(e) == "not_found" else "waiting"


def switched_off_names(lines: Sequence[pf.Row]) -> set[str]:
    """The playlists that are switched off (a name used by two lines is on while one of them is)."""
    return {r.folder for r in lines if not r.enabled} - {r.folder for r in lines if r.enabled}


def row_wait(row: Mapping, off: bool, today: str, held: bool) -> dict:
    """What a row without a file says of its wait, from the row's own `wait`, `next_try` and `hidden` (all null on a
    row with a file). `off`: the view's playlist is switched off. `held`: its "Is this the same song?" question is
    open (`held_songs`): it isn't downloaded or looked for until the answer, whatever else would hold it back."""
    wait = row["wait"]
    if wait is not None and held:
        return {"wait_mark": {"tone": "quiet", "text": wait_text("waiting", False), "tip_text": ASKED_WAIT_TIP},
                "next_try_text": None, "no_file_text": ASKED_NO_FILE_TEXT}
    return {"wait_mark": wait_mark(wait, off, row["next_try"], row["hidden"], today),
            "next_try_text": next_try_text(row["next_try"], today),
            "no_file_text": None if wait is None else no_file_text(wait, row["next_try"], off, row["hidden"], today)}


LIBRARY_FILTER_DOTS = {"all": None, "lossless": "lossless", "good_lossy": "good_lossy", "weak": "weak", "fake": "fake",
                       "upgrade_ready": "lossless"}
# To-do's strip: the dot of a filter that is a quality
TODO_FILTER_DOTS = {"upgrade_ready": "lossless", "not_found": "missing", "weak": "weak", "good_lossy": "good_lossy",
                    "fake": "fake"}


def library_filters(chips: Mapping[str, int], chosen: str) -> list[dict]:
    """The Library's filter strip in its order (`LIBRARY_FILTERS`), each with its count and quality dot; Fake only when
    there are fake files or it is the filter chosen."""
    return [{"key": f, "label": LIBRARY_FILTER_LABELS[f], "count": chips[f], "dot": LIBRARY_FILTER_DOTS[f]} for f in LIBRARY_FILTERS
            if f != "fake" or chips[f] or chosen == f]


def todo_filters(chips: Mapping[str, int], asked: Collection[str]) -> list[dict]:
    """To-do's filter strip in its order (All, then the groups as `TODO_GROUP_KEYS`), each with its count and quality
    dot: All, every filter that holds something, and the ones asked for (kept at zero)."""
    return [{"key": f, "label": words.TODO_FILTERS[f], "count": chips[f], "dot": TODO_FILTER_DOTS.get(f)}
            for f in ("all", *TODO_GROUP_KEYS) if f == "all" or f in asked or chips[f]]


def header_subtitle(subtitle: Sequence[str], songs: Mapping | None, strip: bool) -> list[str]:
    """The header's second line: `subtitle`, most important part first. `songs` (a read playlist only) says how many of
    its songs have a file, and its count is the part after the service (the second). With the filter strip shown
    (`strip`: the view holds a file) the count leaves the header, as the strip says it; without the strip a playlist
    with songs still to download says "0 of 18 downloaded" instead. Every other view, and a playlist whose songs all
    have a file and has no strip, keeps `subtitle`."""
    parts = list(subtitle)
    if songs is None or len(parts) < 2:
        return parts
    if strip:
        return [parts[0], *parts[2:]]
    if songs["listed"] > songs["with_file"]:
        parts[1] = downloaded_of(songs["with_file"], songs["listed"])
    return parts


def folder_crates(folder_kind: str | None, below: int, rows: Sequence[Mapping]) -> dict:
    """What a folder view says of the folders inside it: whether any of its rows (`rows`: before the search and the
    filter) says one as its Subfolder, the column only a watched folder's and a crate's rows fill (a watched folder
    inside it is no crate of it, but counts); and why a watched folder with more than CRATE_LIMIT folders with music
    (`below`, hidden ones too) shows as one row in the sidebar (None otherwise)."""
    return {"has_subfolders": any(r["subfolder"] for r in rows),
            "too_many_text": crates_too_many_note(below) if folder_kind == "watched" and below > CRATE_LIMIT else None}


def row_state(row: Mapping, switched_off: Collection[str]) -> dict:
    """What a Library row's file and playlists mean for the table: whether it plays (its file is there), whether cover
    and title are dimmed (no playlist that is switched on holds the song, never an own file; or the file isn't there)
    and why, for a dimmed row whose file is here. `switched_off`: the names of the switched-off playlists; a song one
    of the others holds again, read since the last sync, is not dimmed."""
    here = row["file_state"] == "here"
    off = not row["in_playlists"] and not row["own"] and all(p in switched_off for p in row["playlists"])
    return {"playable": here, "dim": off or not here, "dim_text": row_dim_text(off, here, len(row["playlists"]))}


def away_mark(file_state: str) -> dict | None:
    """The mark a row's quality column shows when its file (`file_state`: a row's) isn't there to play; None for a file
    that is there and for a song without a file."""
    tag = away_tag(file_state)
    return None if tag is None else {"text": tag, "tip_text": file_state_text(file_state)}


def row_place(place: str | None, playlist: bool) -> dict:
    """A playlist's row says where its file sits when that is not the playlist's own folder (`place` is None there);
    the other views have the Folder column."""
    return {"place_text": in_place(place) if playlist else None}


def row_playlists(names: Sequence[str]) -> dict:
    """The playlists that hold the song, by name, and how many of them follow the first."""
    return {"playlists_text": names_text(names), "playlists_more": max(len(names) - 1, 0)}


def _playlist_songs(record: PlaylistRecord | None, resolve: Callable[[str], str],
                    never: Collection[str] = ()) -> list[tuple[str, object]]:
    """A playlist's read songs in order, each once, as (the song's key or the token no song has, its read track), leaving
    out every song on Never download (`never`: the keys; issue 51 D5): it is never downloaded, so a Library view and
    the sidebar's count don't list it. The way back is the Sync page's Never download list."""
    songs: list[tuple[str, object]] = []
    held: set[str] = set()
    for t in record.tracks if record else ():
        k = resolve(t.token)
        if k not in held and k not in never:
            held.add(k)
            songs.append((k, t))
    return songs


def _also_keys(line: pf.Row, held: Collection[str], with_file: Mapping[str, dict], found: Sites) -> list[str]:
    """The files in a playlist's own Library folder whose song the playlist doesn't hold (its view's `also`)."""
    return [k for k, e in with_file.items()
            if k not in held and fold(found.library_folder(e["path"]) or "") == fold(line.folder)]


def _playlist_rows(line: pf.Row, record: PlaylistRecord | None, state: dict, with_file: Mapping[str, dict], found: Sites,
                   resolve: Callable[[str], str], holders: Mapping[str, list], row: Callable[..., dict],
                   link_of: Callable[[str, dict], dict | None], removal: Callable[[str, dict | None], dict | None],
                   finish: Callable[[dict, str, dict | None], dict], cover: Url | None,
                   asked: Collection[str]) -> _Listing:
    """A playlist's view (D9): its read record's songs in order, each once, one without a file a row too, then `also`:
    the files in its own Library folder whose song it doesn't hold. `record` None: not read yet. `asked`: the songs an
    open "Is this the same song?" question holds."""
    rows: list[dict] = []
    read_at = record.read_at if record else None
    label = f"{PLAYLIST_SERVICES[line.service]} playlist" if line.service else "playlist"
    subtitle = ((lambda n: [label, PLAYLIST_NOT_READ]) if record is None else
                (lambda n: [label, n, *([SWITCHED_OFF_DIM] if not line.enabled else []), f"Library › {line.folder}"]))
    songs_read = _playlist_songs(record, resolve, state.get("never") or {})
    held = {k for k, _ in songs_read}
    for k, t in songs_read:
        e = state["tracks"].get(k)
        if e is not None and k in with_file:
            own = fold(found.library_folder(e["path"]) or "") == fold(line.folder)
            rows.append(row(k, e, position=t.position, place=None if own else found.place(e["path"])))
            continue
        base = {**(e or {"artist": t.artist, "title": t.title, "folder": None, "in_playlists": True}),
                # the song's own length, else the one the playlist gives
                "duration_ms": (e or {}).get("duration_ms") or t.duration_ms,
                "status": "missing", "path": None, "source": None, "cutoff_hz": None, "upgrade": None}
        wait = wait_of(k, e, asked)
        rows.append(finish({**track_row(k, base, cover), "rev": None, "sound_checked": True, "file_state": "no_file",
                            "in_missing_files": False, "removal": removal(k, e),
                            "wait": wait,
                            # when a song nothing usable was found for is looked for again (To-do's next-try line)
                            "next_try": next_due(e) if wait == "not_found" else None,
                            "next_try_text": None,  # `finish` words it (`row_wait`); it stands after its fact (D4.2)
                            "position": t.position, "place": None, "place_text": None, "subfolder": None,
                            "playlists": holders.get(k, [line.folder]), "playlists_text": None,
                            "track_link": link_of(k, e or {})}, k, e))
    also = [row(k, with_file[k], place=None) for k in _also_keys(line, held, with_file, found)]
    # the playlist's songs (D5: what the sidebar counts) and how many have a file
    songs = ({"listed": len(held), "with_file": sum(1 for r in rows if r["file_state"] != "no_file")}
             if record is not None else None)
    return _Listing(rows, subtitle, also, songs, read_at)


class _FolderScope(NamedTuple):
    """Which files a folder view holds: its normalised path, the watched folder it lies in (None: none), its kind
    ("watched", "crate", "library" or None) and the (key, entry) pairs at or below it."""
    nkey: str
    root: str | None
    kind: str | None
    inside: list


def _folder_title(nkey: str, kind: str | None, found: Sites) -> str:
    """A folder view's title: a watched folder's name, a crate's label, else the folder's own name."""
    return found.roots[nkey] if kind == "watched" else found.crates[nkey][1] if nkey in found.crates \
        else PurePosixPath(nkey).name


def _folder_scope(key: str, with_file: Mapping[str, dict], found: Sites) -> _FolderScope:
    nkey = _nfc(key).rstrip("/")
    root = max((r for r in found.roots if nkey == r or nkey.startswith(r + "/")), key=len, default=None)
    kind = ("watched" if root == nkey else "crate" if root is not None
            else "library" if nkey.startswith("Library/") else None)
    inside = [(k, e) for k, e in with_file.items() if kind is not None and _nfc(e["path"]).startswith(nkey + "/")]
    return _FolderScope(nkey, root, kind, inside)


def _folder_rows(key: str, with_file: Mapping[str, dict], found: Sites, away: Mapping[str, str] | None,
                 lines: Sequence[pf.Row], row: Callable[..., dict]) -> _Listing:
    """A folder's view: the files at or below its path (a path nothing is known by still has its view; a vanished one
    is `gone`). Its kind is "watched" (an import folder), "crate", "library" or None (no such folder). A watched
    folder's rows say their crate as `subfolder`, a crate's the folders between."""
    nkey, root, folder_kind, inside = _folder_scope(key, with_file, found)
    title = _folder_title(nkey, folder_kind, found)
    below = found.crate_counts[nkey] if folder_kind == "watched" else \
        sum(1 for c in found.crates if c.startswith(nkey + "/"))
    name = PurePosixPath(nkey).name
    gone = folder_kind is None or (folder_kind != "watched" and not inside)
    away_part = [file_state_text(s)] if (s := _folder_state(away, nkey)) != "here" else []
    rows = []
    for k, e in inside:
        between = _nfc(e["path"])[len(nkey) + 1:].split("/")[:-1]  # the folders from the folder to the file
        sub = None
        if folder_kind == "crate":
            sub = " › ".join(between)
        elif folder_kind == "watched":
            sub = found.crates.get(_nfc(str(PurePosixPath(e["path"]).parent)), ("", " › ".join(between)))[1] \
                if between else ""
        rows.append(row(k, e, subfolder=sub))
    subtitle: Callable[[str], list[str]] = lambda n: [n, "every folder"]
    if folder_kind == "watched":
        count = found.crate_counts[nkey]
        subtitle = lambda n: [n, *away_part, *([folders_with_music(count)] if count else []),
                              place(nkey)]
    elif folder_kind == "crate":
        tip = " › ".join([found.roots[root], *nkey[len(root) + 1:].split("/")])
        subtitle = lambda n: [n, *away_part, tip]
    elif folder_kind == "library":
        used = any(fold(r.folder) == fold(name) for r in lines)
        subtitle = lambda n: [n, *([] if used else [NO_PLAYLIST_USES_IT]), f"Library › {name}"]
    return _Listing(rows, subtitle, title=title, folder_kind=folder_kind, gone=gone, crates_below=below)


def _unlisted(with_file: Mapping[str, dict]) -> list[str]:
    """The keys of the files in no playlist (the "Not in a playlist" view)."""
    return [k for k, e in with_file.items() if not e.get("in_playlists")]


def has_file(e: Mapping) -> bool:
    """Whether the song has a file now (one that waits as missing still counts: it is known where it was)."""
    return e["status"] != "missing" and bool(e.get("path"))


def files_with_file(state: dict) -> dict[str, dict]:
    """The songs that have a file now, by key, in state order: every view's pool."""
    return {k: e for k, e in state["tracks"].items() if has_file(e)}


class LibraryFiles(NamedTuple):
    """The files of a Library view: its title (as `library`'s) and their keys."""
    title: str
    keys: list[str]


def library_files(state: dict, view: str, key: str | None, *, lines: Sequence[pf.Row],
                  records: Mapping[str, PlaylistRecord] | None = None, watched: Iterable[WatchedFolder] = ()
                  ) -> LibraryFiles:
    """The title and the keys of the files `library(...)` lists for a view (all LIBRARY_VIEWS, `key` as there), each
    once, in the view's order, with no filter, search or sort: the set "All" means to Make all lossless files AIFF (plan
    stage D §0.6). A playlist's are its read songs that have a file in the playlist's order, then the files of its own
    Library folder it doesn't hold (`also`); a view nothing is known by (an unknown playlist or folder) holds none. It
    builds no rows and looks at no file. `view` and `key` are the pair `library` answers (`library_target`)."""
    with_file = files_with_file(state)
    if view == "all":
        return LibraryFiles("All tracks", list(with_file))
    if view == "unlisted":
        return LibraryFiles("Not in a playlist", _unlisted(with_file))
    found = sites(state, lines, watched)
    if view == "playlist":
        line = next((r for r in lines if fold(r.folder) == fold(key or "")), None)
        if line is None:
            return LibraryFiles(key or "", [])
        songs = _playlist_songs((records or {}).get(line.ref), _resolver(state), state.get("never") or {})
        held = {k for k, _ in songs}
        return LibraryFiles(line.folder, [*(k for k, _ in songs if k in with_file),
                                          *_also_keys(line, held, with_file, found)])
    scope = _folder_scope(key or "", with_file, found)
    return LibraryFiles(_folder_title(scope.nkey, scope.kind, found), [k for k, _ in scope.inside])


def view_known(state: dict, view: str, key: str | None, *, lines: Sequence[pf.Row],
               watched: Iterable[WatchedFolder] = ()) -> bool:
    """Whether a Library view is one something is known by: a playlist named on a playlists.txt line, a folder that is
    a watched import folder, a crate, or a Library folder holding files. `library_files` of an unknown playlist or folder is
    empty, as of one that is empty; this tells them apart (all and unlisted are always known). It looks at no file."""
    if view == "playlist":
        return any(fold(r.folder) == fold(key or "") for r in lines)
    if view == "folder":
        scope = _folder_scope(key or "", files_with_file(state), sites(state, lines, watched))
        return scope.kind == "watched" or (scope.kind is not None and bool(scope.inside))
    return True


def library_state(view: str, gone: bool, read_at: str | None, library_files: int, view_files: int) -> dict:
    """What a Library view is about, whatever it lists: `gone` (the playlist or folder isn't there any more),
    `library_empty` (no file in the whole library), `has_files` (the view's own rows hold one, `view_files`, before any
    search or filter; a playlist's `also` files do not count) and
    `never_read` (a playlist that is there but was in no read)."""
    return {"gone": gone, "library_empty": not library_files, "has_files": view_files > 0,
            "never_read": view == "playlist" and not gone and read_at is None}


def library_empty(lib: Mapping, query: str, filt: str) -> str | None:
    """Which empty state a view shows instead of its table (a `LibraryEmptyKind`), None when the table has rows.
    `lib`: the answer as built (`empty`, `gone`, `never_read`, `rows`)."""
    if lib["empty"] == "empty_library":
        return "library"
    if lib["gone"]:
        return "gone"
    if lib["rows"]:
        return None
    if lib["never_read"]:
        return "never_read"
    if search_query(query):
        return "search"
    return "empty" if filt == "all" else "filter"


def library_empty_words(lib: Mapping, query: str, filt: str) -> dict:
    """`empty_text`, `empty_body_text` and `empty_kind` of a view (`lib` as for `library_empty`, with `view`, `title` and
    `also`). A playlist whose own part is empty beside its folder's other files (`also`) keeps its table: no
    `empty_kind`, and `empty_text` is the one line that stands for that part."""
    kind = library_empty(lib, query, filt)
    beside = kind not in (None, "library", "gone") and bool(lib["also"])
    return {"empty_text": kind and library_empty_text(kind, lib["view"], lib["title"], query, beside),
            "empty_body_text": None if beside or kind is None else library_empty_body(kind),
            "empty_kind": None if beside else kind}


def applied_sort(view: str, sort: str | None) -> str:
    """The order a view's rows are in, "-" in front for descending: the one asked for, else the view's own (`order` in a
    playlist, `artist` elsewhere). Only a playlist has an order of its own: `order` asked elsewhere is `artist`."""
    asked = sort or ("order" if view == "playlist" else "artist")
    return asked.replace("order", "artist") if view != "playlist" else asked


def to_do_words(in_todo: int, not_lossless: int) -> dict:
    """What the strip says beside "Not lossless yet" about To-do: `to_do_text` and the reason as `to_do_tip_text`
    (None when there is nothing to say). `in_todo`: how many of those `not_lossless` files are in To-do."""
    return {"to_do_text": in_todo_text(in_todo, not_lossless), "to_do_tip_text": in_todo_tip(in_todo, not_lossless)}


def strip_words(by_quality: Mapping[str, int], tracks: int, songs: Mapping | None) -> dict:
    """The strip's two sentences: `lossless_share_text`, the line under the share, and `by_quality_text`, the quality
    bar in words. `tracks`: the view's songs with a file; `songs`: a read playlist's `{listed, with_file}`, else None.
    Its songs without a file are the bar's "waiting"."""
    waiting = max(0, songs["listed"] - songs["with_file"]) if songs else 0
    return {"lossless_share_text": checked_line(by_quality["lossless"], sum(by_quality.values()), tracks, songs),
            "by_quality_text": quality_split(by_quality, waiting)}


def library(state: dict, view: str, key: str | None, query: str, filt: str, sort: str | None, cover: Url | None = None,
            away: Mapping[str, str] | None = None, *, today: date, lines: Sequence[pf.Row],
            records: Mapping[str, PlaylistRecord] | None = None, watched: Sequence[WatchedFolder] = (),
            fetched: list = (), planned: Mapping[str, Sequence[str]] | None = None,
            aiff_stopped: tuple[int, int] | None = None, in_plan: Collection[str] = (),
            held: Collection[str] = ()) -> dict:
    """One view of the library (plan library stage 5, I4, D9-D12). `view`: LIBRARY_VIEWS; `key`: the playlist's folder
    name (as playlists.txt spells it, any case) for "playlist", a folder's snapshot path (`Library/<name>`, or the
    absolute path in an import folder) for "folder", else ignored. filt: LIBRARY_FILTERS. sort: a SORTS key, "-" in
    front for descending (None: "order" in a playlist, else "artist"). `away`: the import folders that are not there
    now (HubApi._away_roots, as track_detail gets it): each row's `file_state` says whether its file is "here",
    "offline" (its drive is not connected) or "folder_missing", decided per folder (file_state without the file
    check: no file is looked at per row, so "file_missing" stays the panel's). `lines`: the playlists.txt lines
    (playlists_file.load(...).rows); `records`: db.playlist_records; `watched`: db.watched_folders.; `fetched`, `planned`: the last read's
    playlists and the aliases its linking added (HubApi's prep): they give each row its `track_link`, the row menu's
    "Open in {Service}", which so is there when the menu opens (no call to a service per row, as track_detail).

    All and Not in a playlist list the files. A playlist lists its read record's songs in order, each once (D9):
    one without a file is a row too (`file_state` "no_file", `wait` "waiting" or "not_found"), and `also` holds the
    files in the playlist's own Library folder whose song the playlist doesn't hold. A folder lists the files at or
    below its path (a path nothing is known by still has its view; a vanished one is `gone`). Only the rows with a
    file count in `summary` and `chips`; the search narrows the rows and `also`. `songs` (a read playlist, else
    None): `{"listed", "with_file"}`, its distinct songs and how many of them have a file, before any search or
    filter: the page words "13 of 18 downloaded" from it. `folder` keeps the old meaning
    (None, NOT_IN_PLAYLIST, the playlist's or the folder's key).

    Stage D: `aiff_stopped` ({batch_id, left} in the answer, null for none): the newest stopped Convert batch that
    started in the Library (`stopped_batch(rows, scope="library:")`), for the header's "Resume · {k} left". The rows
    carry no AIFF answer.

    Issue 43 FC: every row carries `in_missing_files`, whether To-do's Missing files group lists the song
    (`missing.in_group`; true only for a row whose file waits as missing, false for every other row).

    Every row also says what the table shows of it (`row_state`, `row_place`, `row_playlists`) and `in_todo`, whether
    the song is on the To-do list (`in_todo`; `held`: the songs with an open "same song" question, `held_songs`).

    Beside `empty` (why there is nothing to show, for the commands) the answer says which empty state the page shows and
    its words (`library_empty_words`), what the view is about (`library_state`) and `also_text`.

    Issue 51: every row carries `removal`, what its right-click offers to get rid of the song (`removal_of`). `in_plan`:
    the keys of the songs the sync plan holds (HubApi's prep: the actions' `track_id`s), the only songs without a file
    that offer Never download.

    `view` and `key` in the answer are what is answered, which may differ from what was asked (`library_target`: a
    Library folder asked by its name as a playlist). Every row without a file says what it waits for (`row_wait`, its
    words against `today`), and the answer says what the page's header and filter strip show (`header_subtitle`,
    `library_filters`) and what a folder view knows of its folders inside (`folder_crates`)."""
    records = records or {}
    with_file = files_with_file(state)
    found = sites(state, lines, watched)
    answered = library_target(view, key, [r.folder for r in lines],
                              (n for e in with_file.values() if (n := found.library_folder(e["path"]))))
    view, key = answered["view"], answered["key"]
    line = next((r for r in lines if r.folder == key), None) if view == "playlist" else None
    off = line is not None and not line.enabled
    today_iso = today.isoformat()
    resolve = _resolver(state)
    holders = _holders(lines, records, resolve)
    switched_off = switched_off_names(lines)
    find_link = link_finder(list(fetched))

    def link_of(k: str, e: dict) -> dict | None:  # the aliases the last read's linking added count too, as in track()
        return find_link(k, {**e, "aliases": [*(e.get("aliases") or []), *((planned or {}).get(k) or ())]})

    def removal(k: str, e: dict | None) -> dict | None:
        return removal_of(k, e, away, in_plan)

    never = state.get("never") or {}

    def finish(out: dict, k: str, e: dict | None) -> dict:
        """Add to a row the fields that follow from its own (`e` None: no record of the song yet). `place_text` and
        `playlists_text` stand beside their facts already: the command line prints a fact's words in its column."""
        return {**out, "in_todo": in_todo(k, e, held, never), **row_state(out, switched_off),
                "away": away_mark(out["file_state"]), **row_place(out["place"], view == "playlist"),
                **row_playlists(out["playlists"]),
                **row_wait(out, off, today_iso, k in held)}

    def row(k: str, e: dict, **extra) -> dict:
        return finish({**track_row(k, e, cover), "sound_checked": sound_checked(e), "file_state": file_state(e, away),
                       "in_missing_files": file_missing(e) and missing_rule.in_group(e), "removal": removal(k, e),
                       "wait": None, "next_try": None, "next_try_text": None, "position": None,
                       "place": found.place(e["path"]),
                       "place_text": None, "subfolder": None, "playlists": holders.get(k, []), "playlists_text": None,
                       "track_link": link_of(k, e), **extra}, k, e)

    rows: list[dict] = []
    also = folder_kind = read_at = enabled = service = songs = None
    gone = False
    crates_below = 0
    title, shown_key, folder = "All tracks", None, None
    subtitle: Callable[[str], list[str]] = lambda n: [n, "every folder"]
    if view == "unlisted":
        title, folder = "Not in a playlist", NOT_IN_PLAYLIST
        rows = [row(k, with_file[k]) for k in _unlisted(with_file)]
        subtitle = lambda n: [n, "in no playlist"]
    elif view == "all":
        rows = [row(k, e) for k, e in with_file.items()]
    elif view == "playlist":
        title = shown_key = folder = key or ""
        gone = line is None
        if line is not None:
            listing = _playlist_rows(line, records.get(line.ref), state, with_file, found, resolve, holders, row,
                                     link_of, removal, finish, cover, held)
            rows, also, songs, subtitle = listing.rows, listing.also, listing.songs, listing.subtitle
            read_at, enabled, service = listing.read_at, line.enabled, line.service
    else:  # a folder
        shown_key = folder = key
        listing = _folder_rows(key, with_file, found, away, lines, row)
        rows, subtitle, title, folder_kind, gone = (listing.rows, listing.subtitle, listing.title, listing.folder_kind,
                                                    listing.gone)
        crates_below = listing.crates_below
    have = [r for r in rows if r["file_state"] != "no_file"]
    has_any_file = bool(have or also)  # before the search and the filter narrow them: `library_files` holds one
    inner = folder_crates(folder_kind, crates_below, rows)  # likewise before them: its Subfolder column stays
    entries = [state["tracks"][r["track_id"]] for r in have]
    # sound_checked: false while an imported file has only the codec's provisional quality: the page says "sound not
    # checked yet", and no count below holds the file (it still counts under All and in "tracks")
    by = quality_counts(entries)
    counted = sum(by.values())
    # the view at a glance (the panel's overview): unaffected by the search and the filter
    not_lossless = _not_lossless(by)  # checked files: the strip's "Not lossless yet" row
    listed = [e for r, e in zip(have, entries) if has_state_to_do(r["track_id"], e, held, never)]
    lossy_listed = _not_lossless(quality_counts(listed))  # To-do also lists lossless files (a better version waits)
    strip = strip_words(by, len(have), songs)
    summary = {"tracks": len(have), "lossless_share": share_of(by),
               "lossless_share_text": strip["lossless_share_text"], "by_quality": by,
               "by_quality_text": strip["by_quality_text"], "upgrades_ready": sum(1 for r in have if r["upgrade_ready"]),
               "not_lossless": not_lossless, "to_do": len(listed), "not_lossless_in_todo": lossy_listed,
               **to_do_words(lossy_listed, not_lossless)}
    q = search_query(query)
    if q:
        rows = [r for r in rows if matches_search(q, r["artist"], r["title"])]
        also = [r for r in also if matches_search(q, r["artist"], r["title"])] if also is not None else None
    # All counts every row the table lists under it (a read playlist's songs without a file too, never `also`); the
    # quality chips count files, the rows they list
    chips = {f: sum(1 for r in rows if (f == "all" or r["file_state"] != "no_file") and _matches(r, f))
             for f in LIBRARY_FILTERS}
    rows = [r for r in rows if _matches(r, filt or "all")]
    also = [r for r in also if _matches(r, filt or "all")] if also is not None else None
    applied = applied_sort(view, sort)
    for lst in (rows, also or []):
        sort_rows(lst, applied.lstrip("-"), applied.startswith("-"))
    empty = ("gone" if gone else None if rows or also else "empty_library" if not with_file else "no_match")
    facts = library_state(view, gone, read_at, len(with_file), len(have))
    parts = [] if gone else subtitle(tracks_count(len(have)))
    empty_words = library_empty_words({"view": view, "title": title, "empty": empty, "rows": rows, "also": also, **facts},
                                      query, filt or "all")
    return {"title": title, "folder": folder, "view": view, "key": shown_key, "folder_kind": folder_kind,
            "subtitle": parts, "header_subtitle": header_subtitle(parts, songs, summary["tracks"] > 0), "summary": summary,
            "chips": chips, "filters": library_filters(chips, filt or "all"), **inner,
            "rows": rows, "sort": applied,
            "also": also, "also_text": also_text(title, facts["never_read"]) if also else None,
            "also_count_text": count_words(len(also)) if also else None,
            "songs": songs, "read_at": read_at, "enabled": enabled, "service": service,
            "empty": empty, **empty_words, **facts, "has_any_file": has_any_file,
            "aiff_stopped": {"batch_id": aiff_stopped[0], "left": aiff_stopped[1]} if aiff_stopped else None}


def tracks_with_file(state: dict) -> list[dict]:
    """The entries that have a file: what "All tracks" counts."""
    return list(files_with_file(state).values())


CRATE_LIMIT = 25  # more crates than this under one watched folder: the folder is one row, its crates hidden (D8)
FOLDER_STATE = {"unmounted": "offline", "missing": "folder_missing"}  # scanner.away_reason -> FolderState (not "here")


def _natural(text: str) -> list:
    """A sort key that reads numbers as numbers and ignores case ("Set 2" before "Set 10"). Only the runs of 0-9 the
    split takes out are numbers: `②`, `²` or `٣` in a folder's name are digits to `isdigit` and stay text."""
    parts = re.split(r"([0-9]+)", fold(text))
    return [int(part) if i % 2 else part for i, part in enumerate(parts)]


def listed_counts(paths: Iterable[str], folders: Iterable[WatchedFolder]) -> dict[int, int]:
    """How many tracks each watched folder lists, by folder id: the single definition behind the sidebar's number and
    Settings' row. `paths`: the snapshot paths of the files that are there (`tracks_with_file`); a folder counts the
    files at or below it, which are the rows its page lists, so the number says what a click shows. Files the import
    has not read yet or could not read have no song and are not in it (Settings' `waiting` and `unreadable` say
    them); a duplicate's second copy is no track either. The Library folder counts `Library/...`; a file in a watched
    folder inside another counts for both, as both pages list it."""
    parsed = [PurePosixPath(p) for p in paths]
    roots = {f.id: PurePosixPath("Library" if f.kind == "library" else str(f.path)) for f in folders}
    return {i: sum(1 for p in parsed if p != root and p.is_relative_to(root)) for i, root in roots.items()}


def crates(files: Iterable[str], watched: Iterable[str], overrides: Mapping[str, bool]) -> dict[str, dict]:
    """The crates under each watched import folder (plan library stage 5, D8). `files`: the snapshot paths of the
    files that are there (absolute for an import folder); `watched`: the import folders' paths; `overrides`:
    db.crate_overrides (crate path -> shown). A crate is any folder below a watched folder that holds a file itself;
    wrapper folders get no row, and the files directly in the watched folder belong to no crate. A file under two
    watched folders belongs to the deeper one, also when it lies directly in it (that folder is then no crate of the
    outer one: it has its own row). Returns, for every watched path, `{"too_many", "crate_count",
    "crates"}` with the crates in label order (natural numbers, case-folded) as Crate shapes (I4): its `files` are
    the files at or below it (a deeper watched folder's too, as its view lists them), `hidden` is the user's switch or, without one, the default (shown; hidden under a
    folder with more than CRATE_LIMIT crates), `has_crates` says another crate lies below it. A label never depends
    on what is hidden: every crate of every watched folder counts for the same-name rule."""
    roots = {w: PurePosixPath(w) for w in watched}
    holding: dict[str, set[PurePosixPath]] = {w: set() for w in roots}
    below: dict[PurePosixPath, int] = {}
    # worked out per folder, not per file: a library is many thousands of files in a few hundred folders
    for raw, there in Counter(head or slash for head, slash, _ in (f.rpartition("/") for f in files)).items():
        folder = PurePosixPath(raw)
        inside = [w for w, r in roots.items() if folder.is_relative_to(r)]
        if not inside:
            continue
        w = max(inside, key=lambda w: len(roots[w].parts))
        if folder != roots[w]:
            holding[w].add(folder)
        outermost = min(len(roots[w].parts) for w in inside)  # count up to the outermost watched folder
        for d in (folder, *folder.parents):
            if len(d.parts) <= outermost:
                break
            below[d] = below.get(d, 0) + there
    outer = {w: {d: next((a for a in d.parents if a in dirs), None) for d in dirs} for w, dirs in holding.items()}
    same_name = Counter(fold(d.name) for w, found in outer.items() for d, anc in found.items() if anc is None)
    out = {}
    for w, found in outer.items():
        root = roots[w]
        too_many = len(found) > CRATE_LIMIT
        parents = {anc for anc in found.values() if anc is not None}  # a crate has crates when one has it nearest
        rows = []
        for d, anc in found.items():
            way = d.relative_to(root).parts
            label = (f"{anc.name} › {d.name}" if anc is not None
                     else f"{d.name} · {d.parent.name}" if same_name[fold(d.name)] > 1 else d.name)
            rows.append({"path": str(d), "label": label, "name": d.name,
                         "tip": " › ".join([root.name or w, *way]), "files": below[d],
                         "hidden": not overrides.get(str(d), not too_many),
                         "has_crates": d in parents, "search_words": " ".join(way[:-1])})
        rows.sort(key=lambda r: (_natural(r["label"]), r["path"]))
        out[w] = {"too_many": too_many, "crate_count": len(rows), "crates": rows}
    return out


def place(path: str) -> str:
    """A folder's path as the watched-folder list words it (hub-ui `filePlace`, whole): the home folder as "~", a
    folder on another drive as "Example Drive › Music/Old" (the drive's name first, a no-break blank before the "›")."""
    m = re.fullmatch(r"/Users/[^/]+(/.*)?", path)
    if m:
        return f"~{m.group(1)}" if m.group(1) and m.group(1) != "/" else "~"
    segs = path.rstrip("/").split("/")
    if len(segs) > 2 and segs[0] == "" and segs[1] == "Volumes" and segs[2]:
        rest = "/".join(s for s in segs[3:] if s)
        return f"{segs[2]} › {rest}" if rest else segs[2]
    return path


def _ancestors(path: str) -> Iterator[str]:
    """The folders that hold the absolute `path`, outer to inner (string work: asked once per crate of the sidebar)."""
    end = path.find("/", 1)
    while end != -1:
        yield path[:end]
        end = path.find("/", end + 1)


def sidebar_rows(playlists: Sequence[Mapping], watched: Sequence[Mapping], library_folders: Sequence[Mapping],
                 favourites: Collection[str] = (), unmade: Collection[str] = ()
                 ) -> tuple[list[dict], list[dict], list[dict], dict[str, dict]]:
    """The sidebar's rows with what each says and offers (its collection key, its tooltip, why it is away or dimmed,
    whether it is a Favourite, what Show in Finder opens, the folders around a crate), and the Favourites they answer,
    by key. `favourites`: the pinned keys. `unmade`: the playlists (by name) with no folder in Library/ yet, which
    have nothing to show in Finder; a folder that is away has nothing to show either. `playlists`: rows of name, ref, service, enabled, songs; `watched`: entries of
    path, name, place, files, state, too_many, crate_count and their `crates`; `library_folders`: path, name, files.
    A Favourite says what its row says, but a crate's tooltip leaves out that it is hidden from the sidebar: as a
    Favourite it is on screen. `hidden` still says it: a hidden crate has no switch of its own. A folder that is away is
    not dim; its fact is `state_text`."""
    targets: dict[str, dict] = {}
    pinned = set(favourites)

    def favourite(target: str, kind: str, name: str, count: int | None, tip: str, reveal_path: str | None, *,
                  service: str | None = None, enabled: bool = True, path: str | None = None, state: str = "here",
                  around: Sequence[dict] = (), hidden: bool = False) -> None:
        off = not enabled
        targets[target] = {"kind": kind, "name": name, "service": service, "enabled": enabled, "count": count,
                           "path": path, "state": state, "tip_text": tip, "state_text": file_state_text(state),
                           "dim": off, "dim_text": SWITCHED_OFF_DIM if off else None, "hidden": hidden,
                           "reveal_path": reveal_path,
                           "around": list(around)}

    said_playlists = []
    for p in playlists:
        target = f"playlist:{p['ref']}"
        tip = playlist_tip(p["name"], p["service"], p["songs"], p["enabled"])
        off = not p["enabled"]
        shows = None if p["name"] in unmade else f"Library/{p['name']}"
        said_playlists.append({**p, "target": target, "tip_text": tip, "dim": off,
                               "dim_text": SWITCHED_OFF_DIM if off else None, "favourite": target in pinned,
                               "reveal_path": shows})
        favourite(target, "playlist", p["name"], p["songs"], tip, shows, service=p["service"], enabled=p["enabled"])
    said_folders = []
    for f in library_folders:
        target, tip = f"folder:{f['path']}", library_folder_tip(f["name"], f["files"])
        said_folders.append({**f, "target": target, "tip_text": tip, "favourite": target in pinned,
                             "reveal_path": f["path"]})
        favourite(target, "folder", f["name"], f["files"], tip, f["path"], path=f["path"])
    said_watched = []
    for w in watched:
        state, away = w["state"], file_state_text(w["state"])
        target = f"folder:{w['path']}"
        tip = watched_tip(w["place"], w["files"], sum(1 for c in w["crates"] if not c["hidden"]),
                                w["crate_count"], w["too_many"], state)
        here = state == "here"
        favourite(target, "folder", w["name"], w["files"], tip, w["path"] if here else None, path=w["path"], state=state)
        shown = {c["path"]: c["label"] for c in w["crates"] if not c["hidden"]}
        crates_said = []
        for c in w["crates"]:
            def said(hidden: bool, c: Mapping = c) -> str:
                return crate_tip(c["tip"], c["files"], state, w["name"], hidden, w["too_many"], w["crate_count"])
            key = f"folder:{c['path']}"
            shows = c["path"] if here else None
            around = [{"target": target, "name": w["name"]},
                      *({"target": f"folder:{a}", "name": shown[a]} for a in _ancestors(c["path"]) if a in shown)]
            crates_said.append({**c, "target": key, "tip_text": said(c["hidden"]), "state_text": away,
                                "favourite": key in pinned, "reveal_path": shows, "around": around})
            favourite(key, "folder", c["label"], c["files"], said(False), shows, path=c["path"], state=state,
                      around=around, hidden=c["hidden"])
        said_watched.append({**w, "crates": crates_said, "target": target, "tip_text": tip, "state_text": away,
                             "favourite": target in pinned, "reveal_path": w["path"] if here else None})
    return said_playlists, said_watched, said_folders, targets


def collection_switch(target: str, name: str, around: Sequence[Mapping], hidden: bool, enabled: bool,
                      off: Collection[str], read: bool = False) -> dict:
    """The Sync switch of one playlist or folder (`CollectionSwitch`), its tooltips under the `name` its row says.
    `around`: the folders around it, outer to inner (`target`, `name`); `off`: the targets switched off. `enabled`: the
    playlists.txt line is switched on; `read`: the stored read was made while it was on, so the plan may hold rows of a
    line switched off since and its switch works as any other (folders are always `enabled`). `dim` is the row
    switched off on the Playlists page with nothing of it in the plan (neither `enabled` nor `read`), never a folder.
    A folder around it that
    is off keeps it off, whatever its own setting, which is kept. A `hidden` crate has no switch of its own: it goes
    with the innermost folder around it."""
    def switch(on: bool, can: bool, state: str, by: str | None = None, *, held: bool = True,
               dim: bool = False) -> dict:
        """`held`: the switch is its own, so it says what a plan without a row of it holds and how it stands while a
        sync runs; else its `tip_text` holds then too. `dim`: the row is drawn as switched off."""
        return {"on": on, "can": can, "dim": dim, "dim_text": SWITCHED_OFF_DIM if dim else None,
                "tip_text": words.switch_tip(name, state, by),
                "empty_tip_text": words.switch_tip(name, "empty") if held and on else None,
                "locked_tip_text": words.switch_tip(name, "locked_on" if on else "locked_off") if held else None}

    if not (enabled or read):
        return switch(False, False, "off_on_playlists", held=False, dim=True)
    off_around = next((f for f in around if f["target"] in off), None)
    if hidden:
        return switch(off_around is None, False, "follows", around[-1]["name"], held=False)
    on = off_around is None and target not in off
    if off_around is not None:
        return switch(on, False, "under", off_around["name"])
    return switch(on, True, "on" if on else "off")


def sidebar(state: dict, lines: Sequence[pf.Row], todo_count: int, warnings: bool = False, *,
            records: Mapping[str, PlaylistRecord] | None = None, favourites: Sequence[str] = (),
            overrides: Mapping[str, bool] | None = None, watched: Sequence[WatchedFolder] = (),
            away: Mapping[int, str] | None = None, unmade: Collection[str] = (),
            off: Collection[str] = (), read_refs: Collection[str] = ()) -> dict:
    """The sidebar's numbers (plan library stage 5, I4). `lines`: every playlist line of playlists.txt in file order,
    switched-off ones too (playlists_file.load(...).rows). A playlist's `songs` are the distinct songs of its read
    record (D5: a token resolves through a song's key or alias; one never read has None); `records`:
    db.playlist_records. `library_folders` are the folders of Library/ that no line uses, by name, with their path
    and the files at or below, found by the file's place (`Sites.library_folder`), as the folder view lists them. `watched`: db.watched_folders (the Library among them is left out), `away`: folder id
    -> why it isn't there (scanner.away_reason); `watched` entries come by name, each with its crates (`crates`,
    `overrides` = db.crate_overrides). `favourites`: db.favourites; a key whose playlist or folder is gone is left
    out (stored as it is), the rest come resolved in the stored order. `unmade`: the lines' folders that are not in
    Library/ (`sidebar_rows`). `switches` holds the Sync switch of every row, by target (`collection_switch`):
    `off`: the collections switched off (settings.json), `read_refs`: the refs of the lines the stored read was made
    for."""
    records = records or {}
    with_file = tracks_with_file(state)
    # the Library folders by the place of the file, as the folder view lists it (`Sites.library_folder`; D5)
    counts: dict[str, int] = {}
    site = Sites({}, {}, {}, {})
    for e in with_file:
        if (name := site.library_folder(e["path"])) is not None:
            counts[name] = counts.get(name, 0) + 1
    resolve = _resolver(state)

    def songs(ref: str) -> int | None:
        record = records.get(ref)
        return None if record is None else len(_playlist_songs(record, resolve, state.get("never") or {}))

    used = {fold(r.folder) for r in lines}
    playlists = [{"name": r.folder, "ref": r.ref, "service": r.service, "enabled": r.enabled, "songs": songs(r.ref)}
                 for r in lines]
    library_folders = [{"path": f"Library/{n}", "name": n, "files": counts[n]}
                       for n in sorted((n for n in counts if fold(n) not in used), key=lambda n: (fold(n), n))]
    imports = sorted((f for f in watched if f.kind == "import"), key=lambda f: (fold(f.path.name or str(f.path)), str(f.path)))
    found = crates([e["path"] for e in with_file], [str(f.path) for f in imports], overrides or {})
    listed = listed_counts([e["path"] for e in with_file], imports)
    entries = []
    for f in imports:
        root = PurePosixPath(str(f.path))
        entries.append({"path": str(f.path), "name": root.name or str(f.path), "place": place(str(f.path)),
                        "files": listed[f.id],
                        "state": FOLDER_STATE.get((away or {}).get(f.id), "here"), **found[str(f.path)]})
    playlists, entries, library_folders, targets = sidebar_rows(playlists, entries, library_folders, favourites,
                                                               unmade)
    off, read = set(off), {f"playlist:{ref}" for ref in read_refs}
    switches = {target: collection_switch(target, t["name"], t["around"], t["hidden"], t["enabled"], off, target in read)
                for target, t in targets.items()}
    return {"todo": todo_count, "todo_text": todo_signal(todo_count), "all_tracks": len(with_file),
            "not_in_playlist": sum(1 for e in with_file if not e.get("in_playlists")), "limits_warning": warnings,
            "limits_warning_text": limits_signal(warnings),
            "favourites": [{"key": k, **targets[k]} for k in dict.fromkeys(favourites) if k in targets],
            "playlists": playlists, "watched": entries, "library_folders": library_folders, "switches": switches}


def crate_defaults(state: dict, watched: Iterable[WatchedFolder]) -> dict[str, bool]:
    """Every crate of the watched import folders (any depth, whatever the user's switch says) -> whether it shows in the
    sidebar by default: yes, unless its folder holds more than CRATE_LIMIT crates (the one definition of the default:
    `crates` hides by it, `sidebar_targets` and the crate switches' checks take their paths from it). `watched`:
    db.watched_folders."""
    imports = [str(f.path) for f in watched if f.kind == "import"]
    found = crates([e["path"] for e in tracks_with_file(state)], imports, {})
    return {c["path"]: not w["too_many"] for w in found.values() for c in w["crates"]}


def sidebar_targets(state: dict, lines: Sequence[pf.Row], watched: Iterable[WatchedFolder]) -> tuple[set[str], set[str]]:
    """What the sidebar can list right now, without building it (the keys a save checks): the Favourites keys that
    resolve (`playlist:<ref>`, `folder:<path>` of a Library folder, a watched import folder or a crate) and the paths
    of the crates (any depth, whatever the user's switch says) of the watched import folders. The same sets `sidebar`
    resolves its Favourites against. `watched`: db.watched_folders."""
    with_file = tracks_with_file(state)
    site = Sites({}, {}, {}, {})
    used = {fold(r.folder) for r in lines}
    names = {n for e in with_file if (n := site.library_folder(e["path"])) is not None and fold(n) not in used}
    imports = [str(f.path) for f in watched if f.kind == "import"]
    crate_paths = set(crate_defaults(state, watched))
    keys = {f"playlist:{r.ref}" for r in lines} | {f"folder:Library/{n}" for n in names}
    keys |= {f"folder:{w}" for w in imports} | {f"folder:{c}" for c in crate_paths}
    return keys, crate_paths


# --- to-do ---

TODO_GROUPS = [("rekordbox_check", "Check in rekordbox", "the file changed; rekordbox needs a hand"),
               ("missing_file", "Missing files", "not where they were; put a file back and it links again"),
               ("same_song", "Is this the same song?", "a file of yours might be a playlist song"),
               ("duplicate", "Duplicates", "the same song more than once"),
               ("upgrade_ready", "Upgrade ready", "a better version is waiting for you"),
               ("cdj", "Won't play well on CDJs", "CDJs refuse or stutter on these files"),
               ("not_found", "Not found", "nothing usable anywhere"),
               ("weak", "Weak (≤ 17 kHz)", "audibly lossy"),
               ("good_lossy", "Good lossy (~20 kHz)", "hard to hear"),
               ("fake", "Fake lossless", "the Qobuz file is really lossy"),
               ("other", "Other", "something is in the way")]


TODO_GROUP_KEYS = tuple(g for g, _, _ in TODO_GROUPS)
# the groups where several items can be selected at once (`groups[].multi`): each has an action on a selection
MULTI_GROUPS = ("upgrade_ready", "rekordbox_check", "cdj", "missing_file")
FREE_GROUPS = ("not_found", "weak", "good_lossy", "fake")  # where an artist's free download is worth a tag


def _group(e: dict) -> str | None:
    """The To-do group of a song's own state (None: none). A file that waits as missing wins over every other group
    (nothing else can be done with a song whose file isn't there; issue 43 D13); once Download again is asked
    (`file_gone`) the song leaves To-do: the sync downloads it (or puts its parked version in), unless the sync's phase
    refused that placement and the refusal holds (the drive is full, the track is in Cloud Library Sync): then nothing
    happens by itself and the song stays (issue 43 FB, F3). A song with no file row and `file_gone` (after `folder
    remove`) is no "Not found" either: the sync downloads it."""
    if file_missing(e):
        return "missing_file" if missing_rule.in_group(e) else None
    if e["status"] == "missing" and e.get("file_gone"):
        return None
    if not sound_checked(e):  # its quality is only the codec's guess: nothing to do about it yet
        return None
    if e.get("upgrade"):
        return "upgrade_ready"
    return {"missing": "not_found", "weak": "weak", "good_lossy": "good_lossy", "fake": "fake"}.get(quality_class(e))


def todo_listed(k: str, e: dict, held: Collection[str], never: Mapping[str, object]) -> bool:
    """Whether To-do lists the song at all: it is in a playlist (or is the user's own file with a better version
    waiting, or any song whose file waits as missing: issue 43 D8), isn't waiting for an answer to "Is this the same
    song?" (`held`: the plan's questions) and isn't a "never download" song with no file."""
    if k in held:
        return False
    if not e.get("in_playlists") and not (is_own(k) and e.get("upgrade")) and not file_missing(e):
        return False
    return not (e["status"] == "missing" and k in never)


def _listed_group(k: str, e: dict, held: Collection[str], never: Mapping[str, object],
                  others: Collection[str]) -> str | None:
    """The To-do group that lists the song for what it is, CDJ files aside: its state's (`_group`), else "other" when
    something blocks it (`others`: `todo_others`); None when To-do doesn't list it (`todo_listed`)."""
    if not todo_listed(k, e, held, never):
        return None
    return _group(e) or ("other" if k in others else None)


def own_group(k: str, e: dict, held: Collection[str], decided: Collection[str], never: Mapping[str, object],
              others: Collection[str]) -> str | None:
    """The To-do group one song stands in for what it is (`track().actions`), as `todo` puts it there, hidden or not:
    "cdj" for an own file CDJs play badly (not while a question or duplicate group holds it, `decided`), else
    `_listed_group`. A check, a question and a duplicate group are not a song's own group."""
    if cdj_rule.group_members({"tracks": {k: e}}, include_hidden=True, held=decided):
        return "cdj"
    return _listed_group(k, e, held, never, others)


def has_state_to_do(k: str, e: dict | None, held: Collection[str], never: Mapping[str, object]) -> bool:
    """Whether the song has something to do for its own state: To-do lists it in that state's group and it isn't hidden.
    The one rule of a view's `summary.to_do` and of `upgrade_ready_keys`. A song listed only for another reason (an open
    question, a rekordbox check, a CDJ file, "Other") has none. `e` None: a playlist song with no record yet."""
    return e is not None and todo_listed(k, e, held, never) and _group(e) is not None and not e.get("hidden")


def in_todo(k: str, e: dict | None, held: Collection[str], never: Mapping[str, object]) -> bool:
    """A Library row's `in_todo`, whether the song is on the To-do list (its "Open in To-do" lands there): it has
    something to do for its own state (`has_state_to_do`), or its "Is this the same song?" question is open (`held`)."""
    return k in held or has_state_to_do(k, e, held, never)


def held_songs(state: dict, questions: Sequence[Question]) -> set[str]:
    """The playlist songs an open "Is this the same song?" question waits on: not to do anything else with meanwhile."""
    return {q.song_key for q in questions if question_open(q, state)}


def upgrade_ready_keys(state: dict, held: Collection[str] = ()) -> list[str]:
    """The songs of To-do's Upgrade ready list that are not hidden, in state order: the one answer the window's
    Upgrade all and the console's `upgrade list` / `apply --all` share. The console has no plan, so `held` stays
    empty there (a song with a question has no file to upgrade)."""
    never = state.get("never") or {}
    return [k for k, e in state["tracks"].items() if has_state_to_do(k, e, held, never) and _group(e) == "upgrade_ready"]


def _detail(group: str, e: dict, today: date, other: str | None, rb: RekordboxStatus | None = None,
            auto_on: bool = True, same_track: str | None = None) -> str:
    if group == "upgrade_ready":
        return upgrade_detail(e, rb, auto_on, same_track)
    if group == "not_found":
        when = next_check(e, today)
        if when is None or when == "next_sync":
            return "tried again at the next sync"
        days = (date.fromisoformat(when) - today).days
        return f"next try in {days} day{'s' if days != 1 else ''}"
    if group == "other":
        return other or ""
    # the badge already says the kHz: where it came from, and how many kbps for a lossy download
    source = words.SHORT_OWN if is_own_file(e) else words.SHORT_SOURCE.get(e.get("source") or "", "")
    kbps = f"{e['source_kbps']} kbps" if e.get("source_kbps") and e["status"] == "not_lossless" else ""
    return " · ".join(x for x in (source, kbps) if x)


# W8 (plan library stage 4 I12): why a file of the user's own might be a playlist song, and what the duplicates are
QUESTION_ARTIST = "Same title, different artist"
QUESTION_NO_ARTIST = "Same title, no artist in your file"
QUESTION_LONGER = "Same artist and title, {s} s longer"
QUESTION_SHORTER = "Same artist and title, {s} s shorter"
QUESTION_NO_LENGTH = "Same artist and title, the length couldn't be read"
DUPLICATE_AUDIO = "The same audio in {n} files"
DUPLICATE_SONG = "{n} files of the same song"


def question_why(q: Question) -> str:
    """The words for a question's `why` (the file side's length is `delta_s` seconds longer or shorter)."""
    if q.why == "artist":
        return QUESTION_ARTIST
    if q.why == "no_artist":
        return QUESTION_NO_ARTIST
    if q.why == "no_length" or q.delta_s is None:
        return QUESTION_NO_LENGTH
    return (QUESTION_LONGER if q.delta_s > 0 else QUESTION_SHORTER).format(s=abs(q.delta_s))


def file_side(file_id: int, song_key: str | None, path: str, e: dict | None, quality_of: dict, online: bool,
              in_playlist: bool, audio: Url | None = None) -> dict:
    """FileSide: one file of a question or a duplicate group. `e`: the entry of its song (names and length; None when
    the file is linked to no song: the file's name stands in); `quality_of`: the file's own status and cutoff (a
    song's entry can describe another file)."""
    names = e if e is not None else {"artist": "", "title": PurePosixPath(path).stem, "duration_ms": None}
    q = {"status": quality_of.get("status"), "cutoff_hz": quality_of.get("cutoff_hz")}
    return {"file_id": file_id, "id": fmt_id("file", file_id), "song_key": song_key, "path": path,
            "name": PurePosixPath(path).name, "folder_text": PurePosixPath(path).parent.name,
            "format_text": words.file_format(path), "artist": names["artist"] or "",
            "title": names["title"] or "", "duration_s": round((names.get("duration_ms") or 0) / 1000, 1),
            "quality": quality_class(q), "quality_label": quality_label(q), "online": online,
            "audio_url": audio(song_key or "", {"path": path, "file_id": file_id}) if audio and online else None,
            "in_playlist": in_playlist}


def question_open(q: Question, state: dict) -> bool:
    """Whether a question still stands: its own song is in the records with a path (it is gone once answered or
    removed). The one rule of `_question_item`, `decided_songs` and the command line's answer."""
    own = state["tracks"].get(q.own_key)
    return own is not None and bool(own.get("path"))


def _question_item(q: Question, state: dict, cover: Url | None, audio: Url | None,
                   away: Mapping[str, str] | None = None) -> dict | None:
    """The To-do item of a question; None when it is no longer open (`question_open`)."""
    if not question_open(q, state):
        return None
    own = state["tracks"][q.own_key]
    stored = state["tracks"].get(q.song_key)
    track = q.track
    e = stored if stored is not None else {
        "artist": track.first_artist, "title": track.title, "folder": q.folder, "duration_ms": track.duration_ms,
        "status": "missing", "cutoff_hz": None, "source": None, "in_playlists": True, "hidden": False, "upgrade": None,
        "path": None, "added": None}
    side = file_side(q.file_id, q.own_key, own["path"], own, own, file_online(own, away), False, audio)
    pair = {"id": fmt_id("question", f"{q.song_key}~{q.own_key}"), "song_key": q.song_key, "own_key": q.own_key,
            "why": q.why, "delta_s": q.delta_s,
            "track": {"artist": track.first_artist, "title": track.title,
                      "duration_s": round((track.duration_ms or 0) / 1000, 1), "folder": q.folder,
                      "link": _page_link(track.public_link(), track.service)},
            "file": side}
    pair["lines"] = question_lines(pair)
    item = {**track_row(q.song_key, e, cover), "group": "same_song", "detail": question_why(q), "free": False,
            "file_state": row_file_state(own, away), "pair": pair}
    return _with_row(item)


def question_lines(pair: Mapping) -> list[dict]:
    """"Is this the same song?" line for line (`CompareLine`): the playlist song beside the user's file, as title,
    artist, length and where it is. The one line the question's `why` is about `differs`."""
    track, file = pair["track"], pair["file"]
    about = "artist" if pair["why"] in ("artist", "no_artist") else "length"
    length = lambda seconds: words.song_length(seconds) if seconds > 0 else None
    lines = (
        ("title", track["title"], file["title"] or file["name"], None),
        ("artist", track["artist"], file["artist"], None),
        ("length", length(track["duration_s"]),
         None if pair["why"] == "no_length" else length(file["duration_s"]), None),
        ("where", track["folder"], place(str(PurePosixPath(file["path"]).parent)), file["path"]))
    return [{"key": key, "song_text": song or words.NO_VALUE, "file_text": mine or words.NO_VALUE,
             "differs": key == about, "tip_text": tip} for key, song, mine, tip in lines]


def _duplicate_online(g: DuplicateGroup, files: Sequence[DupFile], away: Mapping[str, str] | None
                      ) -> dict[int, bool] | None:
    """Each file's online-ness when every file of the group is there to act on (online now, not held), else None."""
    online = {f.file_id: file_online({"path": f.path, "online": f.online}, away) for f in files}
    if len(files) != len(g.file_ids) or len(files) < 2 or not all(online[f.file_id] and f.usable for f in files):
        return None
    return online


def decided_songs(state: dict, questions: Sequence[Question], duplicates: Sequence[DuplicateGroup],
                  dup_files: Mapping[str, Sequence[DupFile]], counted: Collection[str],
                  away: Mapping[str, str] | None, owners: Mapping[int, str]) -> set[str]:
    """The songs whose own file an open "Is this the same song?" question or a listed duplicate group asks about: that
    decision comes first, so the CDJ group leaves them out (as a parked upgrade's song, `cdj.group_members`'s `held`;
    A8). A question's own song counts while its item lists (`_question_item`); a group's files' songs while the group
    lists or is `counted`. `owners`: file id -> song key (`db.file_songs`), for a counted group's files, whose
    `dup_files` aren't read."""
    held: set[str] = set()
    held.update(q.own_key for q in questions if question_open(q, state))
    for g in duplicates:
        if g.id in counted:
            held.update(owners[i] for i in g.file_ids if i in owners)
        elif (files := dup_files.get(g.id, ())) and _duplicate_online(g, files, away) is not None:
            held.update(f.song_key for f in files if f.song_key)
    return held


def _duplicate_item(g: DuplicateGroup, files: Sequence[DupFile], state: dict, cover: Url | None,
                    audio: Url | None, away: Mapping[str, str] | None = None) -> dict | None:
    """The To-do item of a duplicate group; None unless every file of it is there to act on (online now, not held)."""
    online = _duplicate_online(g, files, away)
    if online is None:
        return None
    sides = []
    for f in sorted(files, key=lambda f: f.file_id):
        e = state["tracks"].get(f.song_key) if f.song_key else None
        sides.append(file_side(f.file_id, f.song_key, f.path, e, {"status": f.status, "cutoff_hz": f.cutoff_hz},
                               online[f.file_id], f.in_playlists, audio))
    first = next((s for s in sides if s["in_playlist"]), sides[0])  # the playlist song's file names the group
    e = state["tracks"].get(first["song_key"]) if first["song_key"] else None
    row = {"track_id": g.id, "artist": first["artist"], "title": first["title"], "folder": (e or {}).get("folder") or "",
           "duration_s": first["duration_s"], "status": (e or {}).get("status") or "lossless",
           "quality": first["quality"], "quality_label": first["quality_label"],
           "cutoff_hz": (e or {}).get("cutoff_hz"), "source": None, "source_name": None,
           "in_playlists": any(s["in_playlist"] for s in sides), "hidden": False, "upgrade_ready": False, "path": first["path"],
           "added": None, "cover_url": cover(first["song_key"], {"path": first["path"]}) if cover and first["song_key"]
           else None, "rev": None}  # a group of files, not one record
    n = len(sides)
    keep, why = recommend(files)
    pair_files = [{**s, "recommended": s["file_id"] == keep, "keep_text": words.keep_file_text(s, sides)} for s in sides]
    item = {**row, "group": "duplicate", "file_state": "here",
            "detail": (DUPLICATE_AUDIO if g.why == "same_audio" else DUPLICATE_SONG).format(n=n), "free": False,
            "pair": {"group_id": g.id, "why": g.why, "files": pair_files, "recommended": keep,
                     "recommended_why": why, "keep_all_text": words.keep_all_text(n),
                     "keep_all_hint_text": words.keep_all_hint_text(n)}}
    return _with_row(item)


RECOMMEND_QUALITY = "Recommended: best quality"
RECOMMEND_AIFF = "Recommended: AIFF keeps tags"


def _sound_rank(f: DupFile) -> tuple:
    """How good a duplicate's audio is, higher better: lossless before lossy, then the higher cutoff."""
    return (f.status == "lossless", f.cutoff_hz or 0)


def _is_aiff(f: DupFile) -> bool:
    return PurePosixPath(f.path).suffix.lower() in (".aiff", ".aif")


def recommend(files: Sequence[DupFile]) -> tuple[int | None, str | None]:
    """Which file of a duplicate group the panel picks for the user to keep, and why in one line; (None, None) when
    there is no clear winner. Only the files themselves decide: the better sound (lossless before lossy, then the
    higher cutoff), then AIFF before any other format (it keeps rekordbox's tags). Being in a playlist or inside
    Library/ breaks no tie: which copy rekordbox uses is the user's knowledge, not the app's."""
    if len(files) < 2:
        return None, None
    ranked = sorted(files, key=lambda f: (_sound_rank(f), _is_aiff(f)), reverse=True)
    best, second = ranked[0], ranked[1]
    if _sound_rank(best) != _sound_rank(second):
        return best.file_id, RECOMMEND_QUALITY
    if _is_aiff(best) and not _is_aiff(second):
        return best.file_id, RECOMMEND_AIFF
    return None, None


SYNC_STARTERS = (batches.AUTO, batches.DOWNLOAD_AGAIN)  # `started_by` of a batch the sync's last phase made


def _placed(tracks: list[dict]) -> int:
    """How many checks of a batch are placements of a missing file's better version (`placed_missing`)."""
    return sum(1 for t in tracks if t["check"]["reason"] == "placed_missing")


def _card_summary(tracks: list[dict]) -> str | None:
    """The summary of a batch's "In rekordbox" card: for the checks that are no placement, the summary of one track or
    of several, by how many have steps to do there (in rekordbox, no clean name; a Convert has the USB step). Without
    those, the placements' summary when there are placements; None when the card has no steps."""
    steps = [t for t in tracks
             if t["check"]["reason"] not in ("placed_missing", "renamed") and t["check"]["in_rekordbox"]]
    if steps:
        return words.CARD_SUMMARY_MANY if len(steps) > 1 else words.CARD_SUMMARY_ONE
    return words.CARD_SUMMARY_PLACED if _placed(tracks) else None


def batch_card(tracks: Sequence[Mapping]) -> dict | None:
    """What is left to do in rekordbox for a batch's open checks, as its panel draws it (`CheckCard`), over its songs as
    built: the numbered steps for them together (`words.batch_steps`) with their summary and, for a batch of converted
    files, their lead; None when no song has a step (each row says why)."""
    steps = words.batch_steps(tracks)
    if not steps:
        return None
    return {"tone": "warn", "summary_text": _card_summary(tracks),
            "lead_text": words.batch_lead([t["check"] for t in tracks]), "steps": steps, "hint_text": None}


def batch_end(result: Mapping, problem: Mapping | None) -> dict:
    """The number, the note and a single song's reason of how a batch ended (`AiffBatchResult.end`, shape `BatchEnd`,
    whose `lists` are `batch_end_lists`'): `result` as built, `problem` the failed job's `{kind, message}`, None for a
    batch that went through. The number of songs done has no words where it would say nothing: the batch holds no song,
    nothing was done in a run that ended early, or the note counts already."""
    done = result["done"]
    counted = result["results"] and (problem is None or (done and problem["kind"] not in ("stopped", "rekordbox_open")))
    unit, text = words.batch_done_words(result["results"]) if counted else (None, None)
    tone, note = words.batch_note(problem) or (None, None)
    song = words.one_song_text(result, note) if result["total"] == 1 else None
    return {"done_text": text, "unit_text": unit, "note_text": note, "note_tone": tone, "song_text": song}


_END_NOT_DONE = ("skipped", "failed")  # a batch row's states listed under `words.not_done_title`
_END_LEFT = ("planned",)  # ... and under `words.left_title`; a `done` or `undone` row is in neither list


def batch_end_songs(results: Sequence[Mapping]) -> list[str]:
    """The keys of the songs `batch_end_lists` lists, and so has to be told about."""
    return [r["track"] for r in results if r["state"] in _END_NOT_DONE + _END_LEFT]


def batch_end_lists(results: Sequence[Mapping], songs: Mapping[str, Mapping]) -> list[dict]:
    """The lists of a batch's end (`BatchEnd.lists`): the songs it skipped or failed, then the songs it did not reach,
    each in the batch's order under the title the Terminal prints too; a list with no song is left out. `songs`: per key
    of `batch_end_songs`, `{name, folder, cover_url}` as the records say them now; a song they no longer have is missing
    there and is named by its key."""
    def row(r: Mapping, tone: str | None, text: str | None) -> dict:
        song = songs.get(r["track"]) or {"name": r["track"], "folder": "", "cover_url": None}
        return {"track_id": r["track"], **song, "tone": tone, "text": text}

    not_done = [row(r, "warn" if r["state"] == "skipped" else "problem", r["message"])
                for r in results if r["state"] in _END_NOT_DONE]
    left = [row(r, None, None) for r in results if r["state"] in _END_LEFT]
    return [{"title_text": title, "rows": rows} for title, rows in
            ((words.not_done_title(results), not_done), (words.left_title(results), left)) if rows]


def batch_how(started_by: str | None, kind: str | None, actions: Collection[str]) -> str | None:
    """The words after the day on a batch, when it is one of three kinds: "Better versions put in during your sync" (it
    only placed: `actions` is `{"place"}`), "Upgraded during your sync" (the sync's last phase made it), "Clean name"
    (a Convert or mixed batch that only renamed); None for any other, which each page words itself (the To-do list: "Same
    track" or "Made AIFF"; `history`: what the batch did). ONE rule for both; `actions` are the batch's item actions
    (`batches.RUNNABLE`), for an open batch the actions of its checks (`_check_actions`)."""
    kinds = set(actions)
    if kinds == {"place"}:
        return BATCH_PLACED
    if started_by in SYNC_STARTERS:  # the sync's last phase, the switch on or off
        return AUTO_BATCH_DETAIL
    if kind in ("convert", "mixed") and kinds == {"rename"}:
        return BATCH_CLEAN_NAME
    return None


def _check_actions(tracks: list[dict]) -> set[str]:
    """The item actions of a batch's open checks that `batch_how` tells apart: `place` (a placement), `rename` (a clean
    name); any other check is `other`."""
    named = {"placed_missing": "place", "renamed": "rename"}
    return {named.get(t["check"]["reason"], "other") for t in tracks}


def _batch_how(started_by: str | None, kind: str | None, tracks: list[dict]) -> str:
    """The words after the day on a batch item in the To-do list: `batch_how`, else "Made AIFF" (a batch of Convert or
    Rename items: `aiff_batches.kind` `convert` or `mixed`), else "Same track"."""
    how = batch_how(started_by, kind, _check_actions(tracks))
    if how is not None:
        return how
    return BATCH_MADE_AIFF if kind in ("convert", "mixed") else "Same track"


def _batch_row_name(n: int, kind: str | None, placed: int) -> str:
    """The name of a batch's row in the To-do list: "{n} tracks upgraded" (Convert and mixed batches: "{n} tracks"),
    "{n} better versions put in" when every check is a placement, "{n} tracks changed" for a mix of both."""
    if placed == n:
        return f"{n} better {'version' if n == 1 else 'versions'} put in"
    if placed:
        return f"{n} tracks changed"
    return f"{n} tracks" if kind in ("convert", "mixed") else f"{n} tracks upgraded"


def _batch_list_title(tracks: list[dict]) -> str:
    """The title of a batch's list on its card: "Made AIFF" (every check a Convert), "Clean names" (every check a
    clean name), "Better versions put in" (every check a placement), "Changed" for any mix, else "Upgraded"."""
    reasons = [t["check"]["reason"] for t in tracks]
    if reasons and all(r == "converted" for r in reasons):
        return "Made AIFF"
    if reasons and all(r == "renamed" for r in reasons):
        return "Clean names"
    if reasons and all(r == "placed_missing" for r in reasons):
        return "Better versions put in"
    return "Changed" if any(r in ("converted", "renamed", "placed_missing") for r in reasons) else "Upgraded"


def _batch_item(batch_id: int, tracks: list[dict], started_by: str | None, kind: str | None, today: date) -> dict:
    """The To-do item of an AIFF batch's open checks (two or more): it looks like its first track's row (a TrackRow,
    so the list can place it) under the key `batch:<id>`; `batch.tracks` are the checks as single items list them.
    `started_by`: who started the batch (`aiff_batches.started_by`; None when unknown): a batch of the sync's
    Auto-upgrade says "Upgraded during your sync" in place of "Same track". `kind`: the batch's own (`aiff_batches.kind`
    `upgrade` | `convert` | `mixed`; None when unknown): a Convert batch says "Made AIFF" (`_batch_how`).
    The item's row words are the batch's, not its first track's (`todo_row`): its name (`_batch_row_name`) over
    "{day} · {how}" (the day against `today`). The batch carries the list's words too, so the window prints them as
    they are: `list_title`, `tip_text` (the tracks' names, the row's tooltip), `day_text` (the day after the list's
    title, `words.on_day`), `card` (the steps for its songs together, `batch_card`), `card_summary` (the summary of its
    "In rekordbox" card, `_card_summary`; null when it has no steps) and `placed_summary` ("better versions in", the one
    of the placements among its checks, null with none: a panel held after an undo may show the placements alone), and
    `buttons` (Done and Undo over its checks, `actions.check_buttons`)."""
    from . import actions  # at call time: actions imports catalog, which imports this module
    started = min((t["check"]["since"] for t in tracks if t["check"]["since"]), default=None)
    key = f"batch:{batch_id}"
    how = _batch_how(started_by, kind, tracks)
    placed = _placed(tracks)
    day = words.day_text(started, today)
    aiff_id = fmt_id("aiff", batch_id)
    from_sync = started_by in SYNC_STARTERS
    buttons = actions.check_buttons([undo_facts(t["track_id"], t["can_undo"], t["check"]) for t in tracks],
                                    from_sync=from_sync, aiff_id=aiff_id)
    item = {**tracks[0], "track_id": key, "key": key, "rev": None, "group": "rekordbox_check",  # a batch has no record
            "detail": f"{started or ''} · {how}".strip(" ·"),
            "batch": {"id": batch_id, "aiff_id": aiff_id, "size": len(tracks), "started": started, "started_by": started_by, "kind": kind,
                      "from_sync": from_sync, "tracks": tracks,
                      "tip_text": words.batch_tip_text(tracks), "list_title": _batch_list_title(tracks),
                      "day_text": words.on_day(started, today), "card": batch_card(tracks),
                      "card_summary": _card_summary(tracks),
                      "placed_summary": words.CARD_SUMMARY_PLACED if placed else None, "buttons": buttons}}
    return _with_row(item, name=_batch_row_name(len(tracks), kind, placed), sub=f"{day} · {how}" if day else how)


def todo_row(item: Mapping, name: str | None = None, sub: str | None = None) -> dict:
    """The row words of a To-do item as built: `item_key` (unique over all groups), `name`, `sub` and `badge`.

    A question is keyed by its playlist song and the user's file it asks about (one song can be asked about more than
    one file), a duplicate group by its id, every other item by its group and song (a song can be in two groups). The
    badge is the quality of the item's track; of a question, its file's (the playlist song has none); of a batch, the
    one its tracks share, else `words.MIXED`. A batch is named by what it did, so its `name` and `sub` are given; a
    song's are its "Artist – Title" and "folder · detail"."""
    group = item["group"]
    pair = item.get("pair")
    if group == "same_song":
        key = f"same_song/{pair['song_key']}/{pair['own_key']}"
    elif group == "duplicate":
        key = f"duplicate/{pair['group_id']}"
    else:
        key = f"{group}/{item['track_id']}"
    batch = item.get("batch")
    if batch:
        badges = {(t["badge"]["tone"], t["badge"]["text"]) for t in batch["tracks"]}
        tone, text = badges.pop() if len(badges) == 1 else ("muted", words.MIXED)
    else:
        seen = pair["file"] if group == "same_song" else item
        tone, text = seen["quality"], seen["quality_label"]
    return {"item_key": key, "name": words.song_name(item) if name is None else name,
            "sub": words.row_sub(item["folder"], item["detail"]) if sub is None else sub,
            "badge": {"tone": tone, "text": text}}


# The groups whose rows dim for a song that no playlist holds any more: the ones about the song itself. A question and a
# duplicate group are about the user's own files, a CDJ file and a rekordbox check about the file or rekordbox's library,
# and Missing files says in its head why its songs are there
DIMMED_OFF_GROUPS = ("upgrade_ready", "not_found", "weak", "good_lossy", "fake", "other")


def todo_row_state(item: Mapping, rb_state: str, running: bool) -> dict:
    """What a To-do item's row shows of its file and playlists: `away` (`away_mark`), `dim` (cover and name dimmed: the
    song left every playlist, never an own file; its file is away; or its Convert has to wait, `aiff`) and `dim_text`
    (why, where no tag says it). `rb_state` / `running`: rekordbox's cached state, as `words.aiff_blocked_text` takes
    them. A batch shows none of it: it stands for several files."""
    if item.get("batch"):
        return {"away": None, "dim": False, "dim_text": None}
    group = item["group"]
    mark = away_mark(item["file_state"])
    if group == "missing_file" and item["file_state"] == "file_missing":  # the group's head says it
        mark = None
    off = group in DIMMED_OFF_GROUPS and not item["in_playlists"] and not item.get("own")
    waits = group == "cdj" and item["aiff"] is not None
    dim_text = row_dim_text(off, mark is None, 0)  # no playlist holds it: none is "switched off"
    if waits:
        dim_text = words.aiff_blocked_text(item["aiff"], "convert", rb_state, running)
    return {"away": mark, "dim": off or mark is not None or waits, "dim_text": dim_text}


def _with_row(item: dict, rb: RekordboxStatus | None = None, name: str | None = None, sub: str | None = None) -> dict:
    """A To-do item as its builder made it, with what every item adds: its row words (`todo_row`) and its row's marks
    (`todo_row_state`). Every item builder ends with it; only a CDJ file's marks ask rekordbox (`rb`)."""
    rb = rb or UNKNOWN_REKORDBOX
    return {**item, **todo_row(item, name, sub), **todo_row_state(item, rb.state, rb.running)}


def group_all_ids(group: str, items: Sequence[Mapping]) -> list[str]:
    """The songs the "all" button of a group (`upgrade_ready`, `cdj`, `missing_file`) selects (`all.ids`), in list
    order: its items that are not hidden, in `cdj` only those with no reason to wait (`aiff` null: the head's `n`).
    Upgrade ready and Missing files keep an item that needs a choice or waits: what runs of the selection is the action's
    to say."""
    return [i["track_id"] for i in items if not i["hidden"] and (group != "cdj" or i["aiff"] is None)]


def _upgrade_all(rows: list[dict], stopped: tuple[int, int] | None) -> dict:
    """`all` and `stopped` of the Upgrade ready group (see `todo`)."""
    n = m = k = 0
    for r in rows:
        if r["hidden"]:
            continue
        if r["same_track"] is None:
            n += 1
        elif r["same_track"] == "needs_choice":
            m += 1
        else:
            k += 1
    return {"all": {"n": n, "m": m, "k": k, "ids": group_all_ids("upgrade_ready", rows)},
            "stopped": {"batch_id": stopped[0], "left": stopped[1]} if stopped else None}


def _cdj_item(k: str, e: dict, problem: cdj_rule.CdjProblem, cover: Url | None, away: Mapping[str, str] | None,
              rb: RekordboxStatus | None, present: Mapping[str, str] | None,
              waits: Mapping[str, str] | None = None) -> dict:
    """An item of the CDJ group (see `todo`). `aiff` is why Convert can't run now, null when it can. When the caller ran
    the group's plan (`waits`: song key -> the reason of every file that waits, `AiffPlan.waits`) a waiting file says
    that reason, the very answer the head's `all.k` counts (a file in Cloud Library Sync waits there, which the stored
    facts can't tell); else, and for a file the plan doesn't hold back, it is `eligible.aiff_action` with the stored
    facts only (no tag read, no timing): none of these files is a clean AIFF, so the stored facts alone decide
    Convert's answer."""
    state_of = row_file_state(e, away)
    _action, verdict = eligible.aiff_action(e, None, rb or UNKNOWN_REKORDBOX, None,
                                            present=(present or {}).get(k) or present_of(state_of))  # type: ignore[arg-type]
    aiff = (waits or {}).get(k) or (verdict.reason if isinstance(verdict, eligible.Skip) else None)
    item = {**track_row(k, e, cover), "group": "cdj", "detail": problem.short, "free": False, "file_state": state_of,
            "cdj": {"reason": problem.reason, "short": problem.short, "words": problem.words}, "aiff": aiff}
    return _with_row(item, rb)


def cdj_counts(plan: Mapping) -> tuple[int, int]:
    """The CDJ group's `all: {n, k}` from the `cdj` scope's `AiffPlan.to_dict()` (plan §1.5): n what Convert all can do
    now (`total`), k what waits (the sum of `waiting[].n`: drive away, no name, rekordbox unreadable, ...)."""
    return plan["total"], sum(w["n"] for w in plan["waiting"])


def stopped_batch(rows: Sequence[AiffBatchRow], *, scope: str | None = None,
                  kinds: Collection[str] | None = None) -> tuple[int, int] | None:
    """(id, items left) of the newest stopped AIFF batch that still has items to do, else None: a group's or the Library
    header's "Resume · k left". `rows`: `db.aiff_batches` (newest first). `scope`: only a batch whose scope starts with
    it (`todo:` for the CDJ group, `library:` for the Library's header); `kinds`: only these `aiff_batches.kind`s
    (`("upgrade",)` for Upgrade ready's). A batch counts wherever it started (`via`): the window shows a stopped
    batch of the terminal's too, when its real scope (`library:<view>[:<key>]`, `todo:cdj`) is the one asked for."""
    for row in rows:
        if row.state != "stopped" or not row.counts["planned"]:
            continue
        if scope is not None and not (row.scope or "").startswith(scope):
            continue
        if kinds is not None and row.kind not in kinds:
            continue
        return row.id, row.counts["planned"]
    return None


def _absolute(root: Path | None, path: str | None) -> str | None:
    """A snapshot path as an absolute one: a path of an import folder is absolute already, a Library path is under the
    music folder `root`; None without a path (or, for a relative one, without a root)."""
    if not path:
        return None
    if PurePosixPath(path).is_absolute():
        return path
    return str(root / path) if root is not None else None


def not_a_string(filt: Collection[str] | None) -> None:
    """The guard of `todo`'s `filt`: a bare string would pass as a collection (`"all" in "all"`, a key as part of a word)."""
    if isinstance(filt, str):
        raise TypeError("filt is a collection of group keys or None, not a string")


def _check_item(k: str, e: dict, size: int, cover: Url | None, away: Mapping[str, str] | None,
                root: Path | None) -> dict:
    """A song's open rekordbox check as a To-do item (`size`: how many open checks its batch has, 1 without one)."""
    check = e["rekordbox_check"]
    item = {**track_row(k, e, cover), "group": "rekordbox_check", "detail": check_status(check),
            "check": check_view(check, size, k, e.get("path"), root), "can_undo": can_undo(e),
            "file_state": row_file_state(e, away)}
    return _with_row(item)


def open_check_item(state: dict, key: str, cover: Url | None = None, away: Mapping[str, str] | None = None,
                    root: Path | None = None) -> dict | None:
    """`_check_item` for one song, None without an open check. A song of a batch gets its own check item, sized as the
    batch's open checks are."""
    e = state["tracks"][key]
    check = e.get("rekordbox_check")
    if not check:
        return None
    batch = check.get("batch")
    size = sum(1 for o in state["tracks"].values()
               if (o.get("rekordbox_check") or {}).get("batch") == batch) if batch else 1
    return _check_item(key, e, size, cover, away, root)


def _one_per_group(duplicates: Sequence[DuplicateGroup]) -> list[DuplicateGroup]:
    """The plan's same-song groups and the records' same-audio ones, one per id: the same audio wins."""
    found: dict[str, DuplicateGroup] = {}
    for g in duplicates:
        if g.id not in found or g.why == "same_audio":
            found[g.id] = g
    return list(found.values())


def _item_order(item: Mapping) -> tuple:
    """The order of a To-do group's items: a batch first, then by folder, artist and title."""
    return "batch" not in item, fold(item["folder"]), fold(item["artist"]), fold(item["title"])


def duplicate_items(duplicates: Sequence[DuplicateGroup], dup_files: Mapping[str, Sequence[DupFile]], state: dict,
                    cover: Url | None = None, audio: Url | None = None,
                    away: Mapping[str, str] | None = None) -> list[dict]:
    """The To-do items of the duplicate groups that are there to act on, in To-do's order."""
    items = (_duplicate_item(g, dup_files.get(g.id, ()), state, cover, audio, away)
             for g in _one_per_group(duplicates))
    return sorted((i for i in items if i is not None), key=_item_order)


def check_card(check: Mapping) -> dict:
    """What is left to do in rekordbox for one open check, as its panel draws it (`CheckCard`), over the check as
    `check_view` built it: the numbered steps with their summary, or no step and the check's whole instruction as the
    card's text. Under the steps stands what was kept as the person edited it in rekordbox, and for a swap with nothing
    kept where a missing track is found."""
    reason = check["reason"]
    steps = words.check_steps(check)
    if not steps:
        return {"tone": "info" if reason in words.NO_WORK_REASONS else "warn", "summary_text": None,
                "lead_text": check["text"], "steps": [], "hint_text": None}
    kept = words.kept_text((check["rekordbox"] or {}).get("kept") or [])
    hint = None
    if reason in ("converted", "repointed"):
        hint = kept
    elif reason == "swapped" and not check["moved"]:
        hint = kept or words.FOUND_BY_AUTO_RELOCATE
    return {"tone": "warn", "summary_text": words.check_summary(reason),
            "lead_text": check["text"] if reason == "converted" else None, "steps": steps, "hint_text": hint}


def _in_folder_of(path: str) -> str:
    """Where the file at `path` is, in words."""
    folder = str(PurePosixPath(path).parent)
    return words.in_folder("" if folder == "." else place(folder))


def check_replaced(item: Mapping, today: date) -> dict | None:
    """What the step behind a check replaced and where it is now (`CheckReplaced`), over the check's To-do item as built:
    the file now, then the old one; None for a step that left nothing behind to show. `undo_text` is null exactly when
    the item can't be undone now."""
    check = item["check"]
    reason = check["reason"]
    if reason not in words.REPLACED_REASONS:
        return None
    path = item["path"]
    lossless = item["quality"] == "lossless"
    if reason == "renamed":  # the same file under another name: both lines are files, whatever folder they are in
        lines = [("file", PurePosixPath(path).name if path else words.REPLACED_CLEAN_NAME, words.REPLACED_NAME_NOW),
                 ("file", check["old_name"] or words.REPLACED_OLD_NAME, words.REPLACED_NAME_BEFORE)]
    else:
        new_name, old_name = words.replaced_names(reason, lossless)
        lines = [("file", new_name, _in_folder_of(path) if path else words.in_folder("")),
                 ("folder", old_name, _in_folder_of(check["old_path"]) if check["old_path"]
                  else words.in_folder(words.REPLACED_SUPERSEDED))]
    return {"title_text": words.replaced_title(reason, lossless),
            "since_text": words.day_text(check["since"], today) or None,
            "files": [{"what": what, "name_text": name, "where_text": where} for what, name, where in lines],
            "undo_text": words.replaced_undo(reason, check["in_rekordbox"]) if item["can_undo"] else None}


def track_decision(track_id: str, e: Mapping, check_item: dict | None, duplicates: Sequence[dict],
                   upgrade: dict | None, today: date) -> dict | None:
    """What stands before anything else can be done with the song (`track().decision`), None when nothing does: its open
    rekordbox check (`check_item`), then the first duplicate group one of its files is in, by its song or its path
    (`duplicates`: `duplicate_items`), then a better version waiting (`upgrade`: the panel's block; not while the song's
    file waits as missing, which has nothing to swap: Download again puts the parked version in)."""
    if check_item is not None:
        from . import actions  # at call time, as above
        song = undo_facts(check_item["track_id"], check_item["can_undo"], check_item["check"])
        return {"kind": "check", "item_id": check_item["track_id"], "item": check_item,
                "card": check_card(check_item["check"]), "replaced": check_replaced(check_item, today),
                "buttons": actions.check_buttons([song])}
    path = e.get("path")
    for item in duplicates:
        if any(f["song_key"] == track_id or (path and f["path"] == path) for f in item["pair"]["files"]):
            return {"kind": "duplicate", "item_id": item["track_id"], "item": item}
    if upgrade is not None and not file_missing(e):
        return {"kind": "upgrade", "item_id": track_id}
    return None


def todo(state: dict, filt: Collection[str] | None, show_hidden: bool, others: dict[str, str], today: date,
         cover: Url | None = None, questions: Sequence[Question] = (), duplicates: Sequence[DuplicateGroup] = (),
         dup_files: Mapping[str, Sequence[DupFile]] | None = None, audio: Url | None = None,
         counted: Collection[str] = (), away: Mapping[str, str] | None = None,
         rb: RekordboxStatus | None = None, present: Mapping[str, str] | None = None,
         stopped: tuple[int, int] | None = None, auto_on: bool = True,
         started_by: Mapping[int, str] | None = None, cdj_all: tuple[int, int] = (0, 0),
         cdj_stopped: tuple[int, int] | None = None, batch_kinds: Mapping[int, str] | None = None,
         cdj_waits: Mapping[str, str] | None = None, decided: Collection[str] = (), root: Path | None = None,
         place: Callable[[str], str] | None = None) -> dict:
    """`filt`: the groups to list (a collection of keys), None for every one (never a bare string: `"all" in "all"`
    reads a group key as part of a word). Each group says whether several of its items can be selected at once
    (`multi`, `MULTI_GROUPS`); `upgrade_ready` and `cdj` also list in `all.ids` the songs their "all" button selects
    (`group_all_ids`). Groups in this order: Check in rekordbox, Missing files, Is this the same song?, Duplicates, Upgrade ready, Won't play well on
    CDJs, Not found, Weak, Good lossy, Fake lossless, Other. `others`: track id -> what blocks it (a move blocked by another file, several
    files that could be it). Hidden tracks are left out unless show_hidden. "Check in rekordbox" lists every track
    with a `rekordbox_check`, hidden or not, so a track can be in two groups; chips["all"] counts each track once.

    The import's (plan library stage 4): `questions` are the plan's "Is this the same song?" (a playlist song a file
    of the user's own might be; the song waits for the answer, so it is not listed as Not found meanwhile).
    `duplicates` are the plan's same-song groups and db.duplicate_groups' same-audio ones together, `dup_files` their
    files (db.group_files); a group in both shows once, as the same audio. D8: the user's own songs are only on
    To-do under Upgrade ready, in a question and in a duplicate group; their quality (Weak, Good lossy, Fake) is
    for the Library to show. `counted`: ids of duplicate groups that are known to be there to act on (every file
    online and not held, as db.duplicate_groups finds them): they count in chips["all"] but are not listed, so the
    sidebar's count needs no `dup_files` for them. `away`: root -> why for the import folders that are not there now
    (file_state). It decides everything that depends on a file being there: a question's side sends `online: false`
    and a duplicate group with a file in one is neither listed nor counted, even if the rows still say online (no
    scan has seen the drive go).

    Stage B (plan rekordbox B §4): `rb` is rekordbox's cached state and `present` the live answer, song key ->
    whether the track's file is there (`here`/`away`/`missing`), worked out by the caller (views do no file I/O); a
    song without an answer goes by its row's `file_state`. Every `upgrade_ready`
    item carries `same_track`, the quick answer (`same_track_reason`: null when Same track can run, else the reason
    key), and the group `all: {n, m, k}` (Same track can run / the edit needs a choice / waits for something else,
    over the group's tracks that are not hidden) and `stopped: {batch_id, left} | null` (`stopped`: the newest stopped
    Same track batch that still has items left). The checks of one AIFF batch with two or more tracks open are one
    item, a `BatchCheckItem` (`key` `batch:<id>`, `batch: {id, size, started, tracks}`), which counts as one in
    `chips`; one open check of a batch stays a plain item. `check_tracks` is the tracks with an open check (a batch
    counts its `size`, hidden tracks too, whatever the filter): the page header counts tracks, `chips` counts items;
    `sub` is that header's second line (`words.todo_sub`); `filters` is the filter strip (`todo_filters`).

    Stage C (plan §3, §4): `auto_on` is Settings' Auto-upgrade switch and `started_by` the AIFF batches' starters, batch
    id -> `aiff_batches.started_by` (the api reads the batches the open checks belong to). An Upgrade ready row's
    `detail` says "Waits for rekordbox to be closed" while the switch is on and the sync met rekordbox open for it, or
    "{Short} · not upgraded at your sync" for a refusal the phase recorded (`upgrade_detail`); a batch item carries
    `batch.started_by` and, for an Auto-upgrade batch, "Upgraded during your sync" as its detail.

    Stage D (plan §1.5, §3): the group `cdj` lists `cdj.group_members(state, include_hidden=True)`: the user's own
    files whose stored facts CDJs play badly, with no parked upgrade, hidden as any item (the one place To-do lists an
    own file outside Upgrade ready, a question and a duplicate; such a song is listed there only). An item is a row
    with `detail` = its `short`, `cdj: {reason, short, words}` and `aiff` (null when Convert can run, else the reason
    key: the reason the `cdj` plan holds the file back for (`cdj_waits`, `AiffPlan.waits`: the very files `all.k`
    counts, a Cloud Library Sync file among them) when the api ran the plan, else, and for a file the plan doesn't
    hold back, `eligible.aiff_action`'s answer from the stored facts and `rb`, rekordbox's state, no timing). The group
    carries `all: {n, k}` (`cdj_all`: n what Convert all can do now, k what waits; the api takes both from the `cdj`
    `aiff_plan`: `total` and the sum of `waiting[].n`) and `stopped: {batch_id, left} | null` (`cdj_stopped`: the newest
    stopped `todo:*` batch, `stopped_batch`). Each group's `head_action` is its head button (`actions.group_action`,
    from those very counts; null for every other group). `batch_kinds`: AIFF batch id -> `aiff_batches.kind` for the batch items
    (a Convert batch says "Made AIFF"). `decided`: the songs an open question or duplicate group asks about
    (`decided_songs`): the CDJ group leaves them out, their decision comes first, and so does the `cdj` plan the
    counts come from.

    `root`: the music folder, for the absolute path of an added file in a check's `person_steps` (a path of an import
    folder is absolute already; without a root the step says no path).

    Issue 43 (plan §5.1, §5.2): the group `missing_file` ("Missing files", second) lists every song whose file waits
    as missing (`models.file_missing`), an own song or one no playlist lists any more included, unless Download again
    was asked (`file_gone`: it leaves To-do). It wins over every group but Check in rekordbox. An item is a row with
    `detail` ("Missing since 12 Nov · was in Techno 2019") and `missing` (`missing.view`: action, why not, words, what
    it will do). `place` (Sites.place) words where the file was. The group carries `all: {download_again, dont_want}`:
    the items not hidden whose main action or `also` button (Don't want it, issue 51) can run now, by action (what the
    head link and `--all` act on)."""
    not_a_string(filt)
    members = cdj_rule.group_members(state, include_hidden=True, held=decided)
    items: dict[str, list] = {g: [] for g, _, _ in TODO_GROUPS}
    batch_checks: dict[int, list[str]] = {}
    for k, e in state["tracks"].items():
        c = e.get("rekordbox_check")
        if c and c.get("batch"):
            batch_checks.setdefault(c["batch"], []).append(k)
    batched = {b: ks for b, ks in batch_checks.items() if len(ks) > 1}
    never = state.get("never") or {}  # "never download": not a to-do
    hidden = 0
    hidden_in: dict[str, int] = {}  # group -> how many hidden items it holds (a one-group listing's empty words)
    listed: set[str] = set()
    held = held_songs(state, questions)  # playlist songs waiting for an answer: not Not found meanwhile
    for q in questions:
        if (item := _question_item(q, state, cover, audio, away)) is not None:  # none: the question went stale, no wait
            items["same_song"].append(item)
            listed.add(q.song_key)
    for g in _one_per_group(duplicates):
        if g.id in counted:
            listed.add(g.id)
        elif (item := _duplicate_item(g, (dup_files or {}).get(g.id, ()), state, cover, audio, away)) is not None:
            items["duplicate"].append(item)
            listed.add(g.id)
    for k, e in state["tracks"].items():
        if e.get("rekordbox_check"):
            bid = e["rekordbox_check"].get("batch")
            if bid in batched:
                if k == batched[bid][0]:  # the batch's one item stands where its first track is
                    items["rekordbox_check"].append(_batch_item(bid, [
                        _check_item(t, state["tracks"][t], len(batched[bid]), cover, away, root) for t in batched[bid]],
                        (started_by or {}).get(bid), (batch_kinds or {}).get(bid), today))
                    listed.add(f"batch:{bid}")
            else:
                items["rekordbox_check"].append(_check_item(k, e, 1, cover, away, root))
                listed.add(k)
        if k in members:  # an own file CDJs play badly: this group only (hidden as any item)
            if e.get("hidden"):
                hidden += 1
                hidden_in["cdj"] = hidden_in.get("cdj", 0) + 1
                if not show_hidden:
                    continue
            items["cdj"].append(_cdj_item(k, e, members[k], cover, away, rb, present, cdj_waits))
            listed.add(k)
            continue
        group = _listed_group(k, e, held, never, others)
        if group is None:
            continue
        if e.get("hidden"):
            hidden += 1
            hidden_in[group] = hidden_in.get(group, 0) + 1
            if not show_hidden:
                continue
        state_of = row_file_state(e, away)
        same = (same_track_reason(e, rb, (present or {}).get(k) or present_of(state_of))
                if group == "upgrade_ready" else None)
        item = {**track_row(k, e, cover), "group": group, "detail": _detail(group, e, today, others.get(k), rb, auto_on, same),
                "free": group in FREE_GROUPS and bool(free_downloads(e)), "file_state": state_of}
        if group == "missing_file":
            item["detail"] = missing_rule.item_detail(k, e, state, place, today)
            item["missing"] = missing_rule.view(k, e, state, place, today)
        if group == "upgrade_ready":
            item["same_track"] = same
        items[group].append(_with_row(item))
        listed.add(k)
    for rows in items.values():
        rows.sort(key=_item_order)
    chips = {"all": len(listed), **{g: len(v) for g, v in items.items()}}
    shown = [r for r in items["missing_file"] if not r["hidden"]]  # what the head link selects (a song that can't act too)
    extra = {"missing_file": {"all": {**{a: sum(1 for r in shown for b in (r["missing"], r["missing"]["also"])
                                                if b and b["action"] == a and b["why_not"] is None)
                                         for a in missing_rule.ACTIONS},
                                      "label": missing_rule.select_all_label(len(shown)),
                                      "ids": group_all_ids("missing_file", items["missing_file"])}},
             "upgrade_ready": _upgrade_all(items["upgrade_ready"], stopped),
             "cdj": {"all": {"n": cdj_all[0], "k": cdj_all[1], "ids": group_all_ids("cdj", items["cdj"])},
                     "stopped": {"batch_id": cdj_stopped[0], "left": cdj_stopped[1]} if cdj_stopped else None}}
    from . import actions  # at call time: actions imports catalog, which imports this module
    groups = []
    for g, label, hint in TODO_GROUPS:
        if not items[g] or (filt is not None and g not in filt):
            continue
        more = extra.get(g, {})
        groups.append({"key": g, "label": label, "hint": hint, "multi": g in MULTI_GROUPS, "items": items[g],
                       "n": len(items[g]), **more,
                       "head_action": actions.group_action(g, more.get("all", {}).get("n", 0), more.get("stopped"))})
    empty = None
    if not chips["all"]:
        empty = "all_lossless" if not hidden else "all_hidden"
    elif not groups:
        empty = "nothing_here"
    # the page header's count of checks is tracks (a batch is one item in `chips` but holds `size` tracks)
    check_tracks = sum(1 for e in state["tracks"].values() if e.get("rekordbox_check"))
    return {"chips": chips, "check_tracks": check_tracks, "sub": words.todo_sub(chips, check_tracks),
            "filters": todo_filters(chips, filt or ()),
            "hidden_count": hidden, "show_hidden": show_hidden, "groups": groups, "empty": empty,
            "empty_text": _todo_empty_text(empty, filt, hidden_in, groups)}


def _todo_empty_text(empty: str | None, filt: Collection[str] | None, hidden_in: Mapping[str, int], groups: Sequence) -> str | None:
    """`empty`'s words for the command line. A listing of one group that holds nothing says so of that group: the
    page's "Everything is lossless." would be false for `question list` while songs wait to be upgraded. A group with
    only hidden items says what the page says of hidden ones. Every other state keeps the page's words."""
    if not groups and filt is not None and len(filt) == 1 and (group := next(iter(filt))) in TODO_GROUP_EMPTY:
        return TODO_EMPTY["all_hidden"] if hidden_in.get(group) else TODO_GROUP_EMPTY[group]
    return TODO_EMPTY.get(empty)


def todo_others(prep, last_report: dict | None) -> dict[str, str]:
    """Track id -> what blocks it: conflicts of the last run, ambiguous files of the preview."""
    out = {}
    for r in (last_report or {}).get("results") or []:
        if r.get("section") == "conflicts" and r.get("track_id"):
            out[r["track_id"]] = "MOVE BLOCKED · a file is in the way"
    for key, _track, _folder, _files in (prep.plan.ambiguous if prep else []):
        out[key] = "SEVERAL FILES · could be this track, nothing done"
    return out


# --- sync screen, before the start ---

OWN_MUSIC = "Your own music"  # the name of an own song's folder when its file's place can't be told


def action_folder(a, e: dict | None, where: Callable[[str], str] | None = None) -> str:
    """The playlist or folder an action is listed under, never empty. A playlist song has its playlist's folder; an
    own song (an upgrade check of an imported file, no playlist) has none, so it goes by the folder its file sits in,
    named as the rest of the app names it (`Sites.place`: "Techno", "Rekordbox Library › Hardtechno")."""
    return result_folder(a, e, where) or OWN_MUSIC


def action_row(a, state: dict, cover: Url | None = None, where: Callable[[str], str] | None = None) -> dict:
    e = state["tracks"].get(a.track_id)
    artist, title = (e["artist"], e["title"]) if e else (a.track.first_artist, a.track.title)
    to_dir = a.dest_dir or f"Library/{a.folder}"
    return {"kind": a.kind, "reason": a.reason or None,
            "track_id": a.track_id, "artist": artist, "title": title, "folder": action_folder(a, e, where),
            "to_dir": to_dir, "to_not_lossless": to_dir.endswith("/not_lossless"),
            "src": a.src, "cover_url": cover(a.track_id, e) if cover and e else a.track.image_url}


Places = Callable[[str], list[tuple[str, str]]]


def song_places(state: dict, lines: Sequence[pf.Row], watched: Iterable[WatchedFolder],
                overrides: Mapping[str, bool] | None = None) -> Places:
    """A file's path -> the folders of the browser column it sits in (issue 37), outer to inner, as (target, name):
    `folder:<path>` with the sidebar's own keys. A file in a watched import folder is in that folder (the deepest one,
    as `crates` decides) and in every crate of it shown in the sidebar that holds it at any depth (a hidden crate has
    no row, so its files go by the folders around it); a file in a Library folder no playlist uses is in that folder;
    a file in a playlist's Library folder is in no folder (the folder is the playlist's). Names as Sync's sections
    name them (`Sites.place`): the watched folder's name, a crate as "Techno › 2019", a Library folder's name.
    `watched`: db.watched_folders; `overrides`: db.crate_overrides."""
    imports = [str(f.path) for f in watched if f.kind == "import"]
    found = crates([e["path"] for e in tracks_with_file(state)], imports, overrides or {})
    roots = {w: PurePosixPath(w) for w in imports}
    shown = {w: [(PurePosixPath(c["path"]), c["path"], c["label"]) for c in found[w]["crates"] if not c["hidden"]]
             for w in imports}
    used = {fold(r.folder) for r in lines}
    site = Sites({}, {}, {}, {})

    def places(path: str) -> list[tuple[str, str]]:
        if (name := site.library_folder(path)) is not None:
            return [] if fold(name) in used else [(f"folder:Library/{name}", name)]
        folder = PurePosixPath(path).parent
        inside = [w for w, r in roots.items() if folder.is_relative_to(r)]
        if not inside:
            return []
        w = max(inside, key=lambda w: len(roots[w].parts))
        root_name = roots[w].name or w
        holding = sorted((c for c in shown[w] if folder.is_relative_to(c[0])), key=lambda c: len(c[0].parts))
        return [(f"folder:{w}", root_name), *((f"folder:{raw}", f"{root_name} › {label}") for _, raw, label in holding)]
    return places


def _members(prep, plan_state: dict, places: Places | None):
    """Song key -> the collections of the browser column it belongs to (issue 37): every playlist line whose read
    holds it (playlists.txt order; a line not read this time by its last stored read, or without one by the songs'
    folder, as the planner keeps them), then the folders its file sits in (`places`). Also returns every collection's
    name. A song in none of them (it can't normally happen: every planned song is in a read or has a file) goes by the
    playlist lines of its folder."""
    resolve = _resolver(plan_state)
    names: dict[str, str] = {}
    playlists: dict[str, list[str]] = {}
    read = {fp.line.line_no: fp for fp in prep.fetched}
    unread = getattr(prep, "unread_folders", frozenset())
    stored = getattr(prep, "unread_members", {}) or {}
    for line in prep.lines:
        target = f"playlist:{line.ref}"
        names.setdefault(target, line.folder)
        if line.line_no in read:
            keys = {resolve(t.key) for t in read[line.line_no].tracks}
        elif line.folder in unread and line.folder in stored:
            keys = {resolve(t) for t in stored[line.folder]}
        elif line.folder in unread:
            keys = {k for k, e in plan_state["tracks"].items() if e.get("in_playlists") and e.get("folder") == line.folder}
        else:
            keys = set()
        for k in keys:
            if target not in (held := playlists.setdefault(k, [])):
                held.append(target)

    def members(key: str) -> list[str]:
        out = list(playlists.get(key, []))
        e = plan_state["tracks"].get(key)
        if places is not None and e and e.get("path"):
            for target, name in places(e["path"]):
                names.setdefault(target, name)
                if target not in out:
                    out.append(target)
        if not out and e and e.get("folder"):
            out = [f"playlist:{line.ref}" for line in prep.lines if line.folder == e["folder"]]
        return list(dict.fromkeys(out))
    return members, names


# --- the Sync's scope and "how many" (the window's planModel words, issue 39 phase 2: engine answers) ---

HOW_MANY_STEPS = (5, 10, 25, 50)  # the number presets, each offered only below the downloads in scope
PLAN_KINDS = ("new", "redownload", "retry", "weekly", "bought")  # the order of the Sync page's strip
ACQUIRE_KINDS = ("new", "redownload", "retry")  # the kinds of a song with no file: it can be set to "never download"


def plan_why(row: Mapping) -> str:
    """Why an action row is in the plan (`SyncKind`): `new`, `retry` (not found last time) or `redownload` for an
    acquisition, `bought` for a bought file to add, `weekly` for an upgrade check. The sync plans no other kinds. Only
    `retry` and `weekly` can be switched off (`settings.SCOPE_KINDS`)."""
    if row["kind"] == "acquire":
        return row["reason"] if row.get("reason") in ("retry", "redownload") else "new"
    return "weekly" if row["kind"] == "upgrade" else "bought"


def _target_on(folders: Sequence[str], target: str, off: Collection[str]) -> bool:
    """A collection of a row's `in` is on. A playlist by its own switch; a folder by its own and those of the folders
    around it (`folders`: the row's, outer to inner): a folder switched off takes its crates along, and a crate switched
    off in a folder that is on is off."""
    if not target.startswith("folder:"):
        return target not in off
    return all(f not in off for f in folders[:folders.index(target) + 1])


def _folders_of(row: Mapping) -> list[str]:
    return [t for t in row["in"] if t.startswith("folder:")]


def in_scope(row: Mapping, off: Collection[str], weekly_off: Collection[str]) -> bool:
    """Whether the Sync does something with this action row (`off`: the collections switched off, `playlist:<ref>` and
    `folder:<path>`; `weekly_off`: the kinds switched off): a collection it is in is on (`collections_on`) and its kind
    is not switched off."""
    return plan_why(row) not in weekly_off and collections_on(row, off)


def collections_on(row: Mapping, off: Collection[str]) -> bool:
    """The row's collections keep it in the sync: it is left out only when every collection its song belongs to (`in`)
    is off: any playlist on keeps it; else its innermost folder and every folder around it must be on. A row in no
    collection has no switch."""
    held = row["in"]
    if not held or any(t.startswith("playlist:") and t not in off for t in held):
        return True
    folders = _folders_of(row)
    return bool(folders) and _target_on(folders, folders[-1], off)


def collection_tips(rows: Sequence[Mapping], names: Mapping[str, str], weekly_off: Collection[str]) -> dict[str, str]:
    """Each collection that holds a plan row whose kind is on (`weekly_off`) -> the tooltip with the count of its
    tracks, one per row, by target. `names`: target -> the collection's name as `SyncPreview.collections` says it; the
    tooltip says it as the browser column's row does, so a crate by its label without its watched folder's name."""
    tracks: Counter[str] = Counter()
    said: dict[str, str] = {}
    for row in rows:
        if not in_scope(row, (), weekly_off):  # the kind half of the Sync's rule: a switched-off folder's rows count
            continue
        folders = _folders_of(row)
        for target in dict.fromkeys(row["in"]):
            tracks[target] += 1
            name = names[target]
            if target in folders[1:]:
                name = name.removeprefix(f"{names[folders[0]]} › ")
            said[target] = name
    return {target: words.switch_count_tip(said[target], n) for target, n in tracks.items()}


def plan_section(row: Mapping, names: Mapping[str, str], off: Collection[str]) -> str:
    """The section a row stands under: its `folder` while the collection of that name is on, else the first playlist it
    is in that is on, else its innermost folder that is on; its `folder` again when nothing it is in is on. `names`: each
    target's name (`SyncPreview.collections`)."""
    folders = _folders_of(row)
    home = next((t for t in row["in"] if names.get(t) == row["folder"]), None)
    if home is None or _target_on(folders, home, off):
        return row["folder"]
    on = [t for t in row["in"] if _target_on(folders, t, off)]
    pick = next((t for t in on if t.startswith("playlist:")), on[-1] if on else None)
    return names.get(pick) or row["folder"]


def _taken(rows: Sequence[Mapping]) -> list[Mapping]:
    """The rows of a plan the sync would take (not `left_out`), in the order it works through them (`run`)."""
    return sorted((r for r in rows if not r["left_out"]), key=lambda r: r["run"])


def plan_sections(rows: Sequence[Mapping], folders: Sequence[str], left: int | None) -> list[dict]:
    """The sections that hold a row the sync would take (not `left_out`), in the order the page draws them: `folders`
    (playlists.txt), then the others as the sync reaches them (`run`). `marked`: a row in it has something to say beside
    its name, for it is no plain new song or it is a download that may wait for the next sync while others run today.
    That is so when the sync would take more downloads than `left`, today's allowance, and some are left (`left` 0: all
    wait, None: no daily limit, so none does). `rows`: every row of the plan's groups, with `kind`, `run`, `why`,
    `section` and `left_out`."""
    taken = _taken(rows)
    may_wait = left is not None and 0 < left < sum(r["kind"] in DOWNLOAD_KINDS for r in taken)
    marked: dict[str, bool] = {}
    for r in taken:
        marked[r["section"]] = (marked.get(r["section"], False) or r["why"] != "new"
                                or (may_wait and r["kind"] in DOWNLOAD_KINDS))
    return [{"name": name, "marked": marked[name]} for name in dict.fromkeys([*folders, *marked]) if name in marked]


def _plan_kind(key: str, count: int, weekly_off: Collection[str]) -> dict:
    """One `PlanKind`."""
    label, tip, why = words.plan_kind_words(key)
    return {"key": key, "label": label, "tip_text": tip, "why_text": why, "count": count, "off": key in weekly_off,
            "can_never": key in ACQUIRE_KINDS}


def plan_kinds(rows: Sequence[Mapping], off: Collection[str], weekly_off: Collection[str]) -> tuple[list, list]:
    """(`SyncPreview.kinds`, `weekly_kinds`): the kinds `rows` have in any collection, in the strip's order, and the two
    that switch, always both. Each count is the rows in collections that are on, a switched-off kind's included."""
    planned = {r["why"] for r in rows}
    counts = Counter(r["why"] for r in rows if collections_on(r, off))
    return ([_plan_kind(k, counts[k], weekly_off) for k in PLAN_KINDS if k in planned],
            [_plan_kind(k, counts[k], weekly_off) for k in SCOPE_KINDS])


def plan_scope(rows: Sequence[Mapping], names: Mapping[str, str], off: Collection[str]) -> tuple[int, str]:
    """(`SyncPreview.scope_tracks`, `scope_text`): how many of `rows` the sync would take (not `left_out`) and where
    they are. A section is a playlist when a playlist the row is in has its name, else a folder; a playlist and a folder
    of one name are one section, of the kind the first row the sync reaches says. No rows: nothing to say."""
    if not rows:
        return 0, ""
    taken = _taken(rows)
    is_playlist: dict[str, bool] = {}
    for r in taken:
        if r["section"] not in is_playlist:
            is_playlist[r["section"]] = any(t.startswith("playlist:") and names.get(t) == r["section"] for t in r["in"])
    playlists = sum(is_playlist.values())
    all_off = not any(collections_on(r, off) for r in rows)
    return len(taken), words.plan_scope_text(len(taken), playlists, len(is_playlist) - playlists, all_off)


def _first_ticks(taken: Sequence[Mapping], n: int | None) -> list[str]:
    """`ticks` of rows that are `_taken` already."""
    done = 0
    out = []
    for r in taken:
        if r["kind"] not in DOWNLOAD_KINDS:
            out.append(r["id"])
        elif n is None or done < n:
            out.append(r["id"])
            done += 1
    return out


def ticks(rows: Sequence[Mapping], n: int | None) -> list[str]:
    """The ids a "how many" choice ticks: every action of `rows` the sync would take (not `left_out`) that is no
    download, and the first `n` downloads in run order (None: every download). `rows`: with `id`, `kind`, `run` and
    `left_out`; the one rule of the window's presets and of the command line's `sync run --how-many`."""
    return _first_ticks(_taken(rows), n)


def _stands_for(offered: Mapping[str, int], total: int, left: int | None) -> dict[str, list[str]]:
    """`SyncPreset.stands_for` by preset key. `offered`: each preset's downloads, by its key, in the order of the
    presets; `total`: the downloads in scope; `left`: today's allowance (None: no daily limit). A choice a person kept
    that is not offered means the preset with as many downloads as it asks for now: a number no more than there are,
    "fits" what is left today, and "all". "Fits" with nothing left today asks for none, so it means no preset while
    there is something to download."""
    asked = {str(n): min(n, total) for n in HOW_MANY_STEPS}
    asked["fits"] = total if left is None else min(left, total)
    asked["all"] = total
    out = {key: [key] for key in offered}
    for choice, n in asked.items():
        if choice not in offered and (same := next((k for k, downloads in offered.items() if downloads == n), None)):
            out[same].append(choice)
    return out


def how_many(rows: Sequence[Mapping], money: dict[str, dict], sections: Sequence[str]
             ) -> tuple[list[dict], str | None]:
    """The "how many" choices of a plan: `([SyncPreset], default key)`. `rows`, `money` and `sections` as
    `sync_outlook` takes them; only the rows the sync would take (not `left_out`) are offered. Downloads are the
    acquisitions and upgrade checks among them (`total`); what is left today is `gate`'s. Offered: 5, 10, 25 and 50
    below `total`; "fits today" when what is left is more than nothing and less than `total` (the number preset that
    equals it is dropped); and all of them. No row to take: none. A preset ticks what `ticks` does; `outlook` is
    `sync_outlook` of those ticks; the default is "fits" when it is offered, else "all"."""
    taken = _taken(rows)
    if not taken:
        return [], None
    total = sum(r["kind"] in DOWNLOAD_KINDS for r in taken)
    money_gate = gate(money)
    left = None if money_gate is None else money_gate["remaining"]
    fits = left is not None and 0 < left < total
    offered = [(str(n), str(n), n) for n in HOW_MANY_STEPS if n < total and not (fits and n == left)]
    if fits:
        offered.append(("fits", f"{left:,} · fits today", left))
    offered.append(("all", f"All {total:,}" if total else "All", total))
    offered.sort(key=lambda o: o[2])
    meant = _stands_for({key: n for key, _, n in offered}, total, left)
    outlook = _outlooks(taken, True, money, sections)
    presets = []
    for key, label, n in offered:
        selected = _first_ticks(taken, n)
        presets.append({"key": key, "label": label, "chip_text": words.how_many_chip(key, label, n), "downloads": n,
                        "stands_for": meant[key], "selected": selected, "outlook": outlook(selected)})
    return presets, "fits" if fits else "all"


def _service_use(row: Mapping) -> dict:
    """One `ServiceUse`, of a row of `split`. An account with nothing left has its whole share used."""
    text, short = words.service_use(row)
    uses, left = row["uses"], row["left"]
    share = None if uses is None else uses / left if left else 1.0
    return {"service": row["service"], "name": words.SHORT_SOURCE[row["service"]], "text": text, "short_text": short,
            "share": share}


def day_bar(today: int, later: int | None, later_days: int | None, empty_text: str, used: int | None = None,
            allowance: int | None = None) -> dict:
    """A `DayBar`: `today` downloads in this run and `later` wait for the days after (null: no daily limit, so nothing
    does), `later_days` of them (null: no limit gives a number). `used` and `allowance` draw the whole day: what earlier
    runs took ahead of this one and what is left of the day after it, which a lowered limit leaves at nothing.
    `empty_text` says why a bar with no part is empty."""
    whole_day = later is not None and used is not None and allowance is not None
    counts = {"used": used if whole_day else 0, "today": today, "later": later or 0,
              "free": allowance - used - today if whole_day and not later else 0}
    parts = {part: {"count": n, "text": words.day_segment(part, n, later_days, whole_day)} if n > 0 else None
             for part, n in counts.items()}
    return {**parts, "text": " · ".join(p["text"] for p in parts.values() if p) or empty_text,
            "note_text": words.NO_DAILY_LIMIT if later is None else None}


def _section_heads(totals: Mapping[str, int], sections: Sequence[str], chosen: Sequence[Mapping], waits: set[str]
                   ) -> list[dict]:
    """`SyncOutlook.sections`: the heads of `sections`. `totals`: the rows the sync would take, by section; `chosen`:
    the ticked ones among them; `waits`: the ids of the ticked downloads that wait for the next sync."""
    ticked = Counter(r["section"] for r in chosen)
    waiting = Counter(r["section"] for r in chosen if r["id"] in waits)
    downloads = Counter(r["section"] for r in chosen if r["kind"] in DOWNLOAD_KINDS)
    return [{"name": name, "total": totals[name], "ticked": ticked[name],
             "text": words.section_ticks(ticked[name], totals[name], waiting[name]),
             "all_wait": 0 < waiting[name] == downloads[name], "all_ticked": ticked[name] == totals[name],
             "none_ticked": not ticked[name]} for name in sections]


def _outlooks(taken: Sequence[Mapping], planned_any: bool, money: dict[str, dict], sections: Sequence[str]
              ) -> Callable[[Collection[str]], dict]:
    """What `sync_outlook` says of one plan, for whatever ticks: what doesn't depend on them is worked out once, so
    that a preview's presets cost little. `taken`: the plan's rows as `_taken` gives them; `planned_any`: the plan has a
    row at all."""
    money_gate = gate(money)
    there = sum(r["kind"] in DOWNLOAD_KINDS for r in taken)
    totals = Counter(r["section"] for r in taken)
    used_up = money_gate is not None and money_gate["remaining"] == 0

    def outlook(selected: Collection[str]) -> dict:
        ticked = set(selected)
        chosen = [r for r in taken if r["id"] in ticked]
        downloads = [r["id"] for r in chosen if r["kind"] in DOWNLOAD_KINDS]
        today = len(downloads) if money_gate is None else min(len(downloads), money_gate["remaining"])
        next_sync = downloads[today:]
        run_tracks = len(chosen) - len(next_sync)
        time_value, time_unit = words.run_time(run_minutes(today), run_tracks)
        later = later_days = None
        if money_gate is not None:
            later = there - today
            if money_gate["limit"] > 0:  # days_to_load divides by it
                later_days = days_to_load(later, money_gate["remaining"] - today, money_gate["limit"])
        services = [_service_use(a) for a in (split(len(downloads), money) if downloads else [])
                    if not (used_up and a["left"] == 0)]
        # a plan with no row at all has nothing switched off either: there is just nothing to tick
        if planned_any:
            blocked_text = words.start_blocked_text(len(taken), len(chosen), run_tracks)
            empty_text = words.day_bar_empty(len(taken), len(chosen))
        else:
            blocked_text = empty_text = words.NOTHING_TICKED
        # `later` counts the unticked downloads too: the line is for when the bar's later part is another number
        waiting = len(next_sync) if not used_up and len(next_sync) != later else 0
        return {"run_tracks": run_tracks, "time_value_text": time_value, "time_unit_text": time_unit, "today": today,
                "later": later, "later_days": later_days, "next_sync": next_sync, "services": services,
                "sections": _section_heads(totals, sections, chosen, set(next_sync)),
                "limit_reached": used_up and bool(downloads), "start_text": words.start_label(run_tracks),
                "day_bar": day_bar(today, later, later_days, empty_text),
                "waiting_text": words.outlook_waiting(waiting) if waiting else None,
                "blocked": blocked_text is not None, "blocked_text": blocked_text}
    return outlook


def sync_outlook(rows: Sequence[Mapping], selected: Collection[str], money: dict[str, dict],
                 sections: Sequence[str]) -> dict:
    """What the ticked songs of a plan mean before a start (`SyncOutlook`). `rows`: every row of the plan's groups, with
    `id`, `kind`, `run`, `section` and `left_out`; `selected`: the ticked ids, as `start_sync` takes them; `money`:
    `moneys()`; `sections`: the names of the plan's sections in their order (`plan_sections`). A ticked row that is left
    out counts nowhere, and so does an id no row has (refusing that one is the caller's).
    The ticked downloads over today's allowance (`gate`) are `next_sync`, in run order, and the rest of the ticked rows
    run today. `later` counts the downloads in scope this run leaves, ticked or not; null without a daily limit.
    `services` says what the ticked downloads use of each account (`split`); once nothing is left to download today, an
    account with nothing left is not said."""
    return _outlooks(_taken(rows), bool(rows), money, sections)(selected)


NEXT_SYNC_FIELDS = ("run_tracks", "time_value_text", "time_unit_text", "limit_reached", "blocked_text")  # `DashboardReady`'s


def next_sync(rows: Sequence[Mapping], money: dict[str, dict]) -> dict:
    """The `SyncOutlook` of the sync that starts by itself: the default choice of a plan's `rows` (`plan_rows`,
    `how_many`), which `sync run` takes without a flag; `money`: `moneys()`. No choice (every row is left out) is the
    outlook of no tick, which says why. A plan without a row blocks nothing: it is up to date, which the page says
    instead. The outlook names no section."""
    presets, default = how_many(rows, money, [])
    outlook = next((p["outlook"] for p in presets if p["key"] == default), None) or sync_outlook(rows, [], money, [])
    return outlook if rows else {**outlook, "blocked": False, "blocked_text": None}


def search_query(text: str | None) -> str:
    """What a search box's words are looked for as: case and accents ignored, as the command line's `track find`."""
    return search_fold(text or "").strip()


def matches_search(query: str, artist: str, title: str) -> bool:
    """Whether a song is found by `query` (`search_query`): the words are in its artist and title. The one rule of the
    Library's search, `sync_preview`'s `search` and the command line's."""
    return query in search_fold(f"{artist} {title}")


def start_notes(on: bool, ready: int, place_notes: Mapping[str, str] | None) -> dict:
    """The note under Start (`StartNotes`). `on`: the Auto-upgrade switch; `ready`: the upgrades the sync's last phase
    would put in place; `place_notes`: `{closed, open}` the placements' sentence, None with nothing to place. With
    upgrades coming, rekordbox open is a warning and closed a plan, each followed by the placements' sentence; without
    any, the placements' sentence is the whole note. Unknown claims nothing about rekordbox: only the placements'
    "closed" sentence."""
    def note(tone: str, text: str, place_text: str | None = None) -> dict:
        return {"tone": tone, "text": text, "place_text": place_text}
    places = place_notes or {}
    unknown = note("info", places["closed"]) if places else None
    if not (on and ready):
        return {"closed": unknown, "open": note("warn", places["open"]) if places else None, "unknown": unknown}
    return {"closed": note("info", words.auto_plan_line(ready), places.get("closed")),
            "open": note("warn", words.before_start_line(ready), places.get("open")), "unknown": unknown}


def note_line(note: Mapping | None) -> str | None:
    """A `StartNote` as one line, its two sentences one after the other; None without a note."""
    return " ".join(t for t in (note["text"], note["place_text"]) if t) if note else None


def plan_groups(todo: Sequence) -> list[tuple[str, str, list]]:
    """The actions of a plan in the groups of `PLAN_LABELS`, as (key, label, actions), each in the order the sync works
    through them; a group without an action is left out."""
    groups: dict[str, list] = {}
    for a in todo:
        groups.setdefault(f"acquire:{a.reason}" if a.kind == "acquire" else a.kind, []).append(a)
    return [(key, label, groups[key]) for key, label in PLAN_LABELS if key in groups]


class PlanIndex(NamedTuple):
    """What the rows of one plan are looked up in, worked out once for all of them (`plan_index`)."""
    members: Callable[[str], list[str]]  # a song's key -> the targets of the collections it belongs to (`_members`)
    names: Mapping[str, str]  # a target -> its name; `members` adds a folder's as it first meets it
    id_of: Callable[[Action], str]  # an action's id on the wire (`run.action_ids`)


def plan_index(prep, places: Places | None) -> PlanIndex:
    """`places`: `song_places`, the folders a file sits in."""
    from .. import run  # at call time: run imports this module
    members, names = _members(prep, prep.state, places)
    ids = run.action_ids(prep)
    return PlanIndex(members, names, lambda a: ids[run.action_key(a)])


def plan_rows(prep, todo: Sequence, off: Collection[str], weekly_off: Collection[str], index: PlanIndex,
              where: Callable[[str], str] | None = None) -> list[dict]:
    """A plan's rows as far as the choice and the outlook need them (`how_many`, `sync_outlook`), without names, covers
    and words: `id`, `kind`, `in` (the collections its song belongs to), `run` (its place in `todo`, the order the sync
    works through), `left_out` (the switches `off` and `weekly_off` leave it out) and `section` (what it stands under).
    In the order the page groups them (`plan_groups`). `todo`: `planned`'s actions to do. `where`: as `action_row`'s;
    only the `section` of an own song's row reads it, so a caller that shows no section passes none."""
    order = {id(a): i for i, a in enumerate(todo)}
    rows = []
    for _, _, actions in plan_groups(todo):
        for a in actions:
            held = index.members(a.track_id)
            row = {"kind": a.kind, "reason": a.reason or None, "in": held,
                   "folder": action_folder(a, prep.state["tracks"].get(a.track_id), where)}
            rows.append({"id": index.id_of(a), "kind": a.kind, "in": held, "run": order[id(a)],
                         "left_out": not in_scope(row, off, weekly_off),
                         "section": plan_section(row, index.names, off)})
    return rows


def read_songs(prep) -> set[str]:
    """The keys of the songs the read holds in its playlists."""
    return {t.key for fp in prep.fetched for t in fp.tracks}


def up_to_date_text(prep) -> str:
    """"5 playlists · 49 tracks", under "Up to date" on Sync and the Dashboard: what the read holds."""
    return words.up_to_date_line(len(prep.lines), len(read_songs(prep)))


def sync_preview(read: ReadView, state: dict, settings: Settings, today: date, now: datetime, reading: bool,
                 cover: Url | None = None, logins: Sequence[tuple[str, bool]] = (),
                 where: Callable[[str], str] | None = None, places: Places | None = None,
                 auto_upgrade: dict | None = None, lines: Sequence[pf.Row] = (), sync_running: bool = False) -> dict:
    """The check before the start: every planned action in groups, each with the id the page sends back ticked.
    `auto_upgrade` (issue 33 stage C, issue 43): `SyncPreviewAutoUpgrade` from the api (`ready`: the upgrades the sync's
    last phase would put in place; `places`: the missing songs it would give their parked better version; None: the
    switch is off and nothing is to be placed), passed on as it is; null as well while there is no preview.
    `where`: a file's path -> its folder's name (`Sites.place`), for the own songs that belong to no playlist.
    `places`: `song_places`, the folders a file sits in. Each row's `in` lists the collections of the browser column
    its song belongs to (`_members`; Sync's switches leave a row out only when every one of them is off, issue 37),
    and `collections` names each of them (target -> name). Every row says `why` it is planned; a row of `groups` also
    the `section` it stands under and whether the switches leave it out, and `sections` lists those the sync takes rows
    from (`plan_sections`). `lines`: the lines of playlists.txt (`read_status`); `sync_running`: a sync of any process
    runs (`auto_read_due`)."""
    prep = read.prep
    status = read_status(read, now, reading, logins, lines)
    if prep is None:
        return {"read_status": status, "auto_read_due": auto_read_due(status, "no_preview", sync_running),
                "counts": None, "groups": [], "estimate": None, "never": [], "folders": [],
                "in_playlists": None, "ambiguous": [], "dropped": [], "notes": [], "empty": "no_preview",
                "waiting_answers": 0, "waiting_answers_text": None, "deferred_checks": 0, "deferred_checks_text": None,
                "collections": {}, "auto_upgrade": None,
                "left_out_text": None, "left_out_where_text": None, "limits_text": None, "never_text": None,
                "dropped_text": None, "ambiguous_text": None, "notes_text": None, "up_to_date_text": None,
                "read_id": read.read_id, "plan_id": None, "presets": [], "default_how_many": None, "search": None,
                "sections": [], "kinds": [], "weekly_kinds": [], "scope_tracks": 0, "scope_text": "",
                "collections_text": {}}
    plan_state = prep.state
    index = plan_index(prep, places)
    names = index.names

    def row(a, row_id: str, held: list[str]) -> dict:
        shown = action_row(a, plan_state, cover, where)
        return {**shown, "why": plan_why(shown), "id": row_id, "in": held}
    m = moneys(state, settings, today)
    todo, never = planned(prep, state)
    facts = iter(plan_rows(prep, todo, settings.scope_off, settings.weekly_off, index, where))  # in `plan_groups`' order

    def planned_row(a) -> dict:
        f = next(facts)
        return {**row(a, f["id"], f["in"]), "run": f["run"], "section": f["section"], "left_out": f["left_out"]}
    grouped = [{"key": key, "label": label, "actions": [planned_row(a) for a in actions]}
               for key, label, actions in plan_groups(todo)]
    size = sync_estimate(todo, m)
    rows = [r for g in grouped for r in g["actions"]]
    folders = [line.folder for line in prep.lines]
    sections = plan_sections(rows, folders, size["left"])
    presets, default = how_many(rows, m, [s["name"] for s in sections])
    kinds, weekly_kinds = plan_kinds(rows, settings.scope_off, settings.weekly_off)
    scope_tracks, scope_text = plan_scope(rows, names, settings.scope_off)
    empty = None if todo else "up_to_date"
    waiting = len({q.song_key for q in prep.plan.questions})
    never_rows = [row(a, index.id_of(a), index.members(a.track_id)) for a in never]
    ambiguous = [{"track_id": key, "artist": t.first_artist, "title": t.title, "folder": folder, "files": files}
                 for key, t, folder, files in prep.plan.ambiguous]
    dropped = [{"track_id": k, "artist": plan_state["tracks"][k]["artist"], "title": plan_state["tracks"][k]["title"],
                "folder": plan_state["tracks"][k]["folder"]} for k in prep.plan.dropped]
    notes = list(prep.plan.notes)
    left_out = [r for r in rows if r["left_out"]]
    # what is switched off and keeps one of them out: of a row's collections only when none of them keeps it
    off = {t for r in left_out if not collections_on(r, settings.scope_off) for t in r["in"] if t in settings.scope_off}
    return {"read_status": status, "auto_read_due": auto_read_due(status, empty, sync_running),
            "counts": plan_counts(todo), "kinds": kinds, "weekly_kinds": weekly_kinds,
            "scope_tracks": scope_tracks, "scope_text": scope_text,
            "left_out_text": words.left_out_text(len(left_out), scope_tracks),
            "left_out_where_text": words.left_out_where(
                any(t.startswith("playlist:") for t in off), any(t.startswith("folder:") for t in off),
                any(r["why"] in settings.weekly_off for r in left_out)),
            "groups": grouped, "estimate": size,
            "limits_text": words.limits_line(size["limit"] if size["left"] is not None else None,
                                             any(p["key"] == "fits" for p in presets)),
            "never": never_rows, "never_text": words.plan_fold("never", len(never_rows)),
            "folders": folders,
            "in_playlists": len(read_songs(prep)),
            "ambiguous": ambiguous, "ambiguous_text": words.plan_fold("ambiguous", len(ambiguous)),
            "dropped": dropped, "dropped_text": words.plan_fold("dropped", len(dropped)),
            "notes": notes, "notes_text": words.plan_fold("notes", len(notes)), "empty": empty,
            "up_to_date_text": up_to_date_text(prep) if empty == "up_to_date" else None,
            # W9: songs held for "Is this the same song?", first upgrade checks of imported music the cap left for later
            "waiting_answers": waiting, "waiting_answers_text": words.waiting_answers_text(waiting),
            "deferred_checks": prep.plan.deferred_checks,
            "deferred_checks_text": words.deferred_checks_text(prep.plan.deferred_checks),
            # every collection a row is in, by its target (the browser column's key) -> its name (issue 37)
            "collections": names, "auto_upgrade": auto_upgrade, "read_id": read.read_id,
            # beside each: what the column's tooltip says it holds; a playlist renamed since the read goes by its new name
            "collections_text": collection_tips(
                rows, {**names, **{f"playlist:{line.ref}": line.folder for line in lines if line.ref}},
                settings.weekly_off),
            # the id the plan is stored under is the api's to give (`HubApi.sync_preview` saves it): a view stores nothing
            "plan_id": None, "presets": presets, "default_how_many": default, "search": None,
            "sections": sections}


# --- watched folders (Settings, Setup; plan library stage 4 I11) ---

AWAY_STATE = {"unmounted": "offline", "missing": "missing"}  # scanner.away_reason -> a watched folder row's state


def folder_name(folder: WatchedFolder) -> str:
    """A watched folder's name as the lists and sentences say it: the Library's own, else the last part of its path."""
    return "Library" if folder.kind == "library" else PurePosixPath(str(folder.path)).name or str(folder.path)


def named_apart(names: Iterable[str], name: str) -> bool:
    """Another folder in `names` (every watched folder's name, `name`'s own among them) has the same name, case aside:
    then its short path is said with it. The one rule behind `label_text`, the row of the folders and the removal
    question."""
    return sum(fold(n) == fold(name) for n in names) > 1


def folder_named_apart(folders: Iterable[WatchedFolder], folder: WatchedFolder) -> bool:
    """`named_apart` for `folder` among `folders` (db.watched_folders), without building the folders' answer."""
    return named_apart((folder_name(f) for f in folders), folder_name(folder))


def watched_folders(folders: Sequence[WatchedFolder], counts: Mapping[int, ImportCounts], away: Mapping[int, str],
                    listed: Mapping[int, int], unreadable: Sequence[tuple[PurePosixPath, str]], waiting: int, stopped: bool,
                    phase: str | None, home: str, crates: Mapping[str, dict] | None = None) -> dict:
    """The watched folders and how far their import is. `folders`: db.watched_folders (the Library first); `counts`:
    db.import_counts; `away`: folder id -> why its path isn't there now ("unmounted" |
    "missing", scanner.away_reason); `listed`: `listed_counts`' answer,
    the tracks each folder lists (the sidebar's number: one definition for both); `unreadable`: db.import_unreadable (path, reason); `waiting`: db.import_left, the files an import would work
    through now (offline drives' left out); `stopped`: the user stopped an import (kept in library.db until Continue import);
    `phase`: the running import's phase (ImportProgress.phase), None when none runs; `home`: the home folder (`~` in a
    path); `crates`: `crates()`' answer by
    folder path (Settings' switches): each import row gets `crates` (all of them, label order) and `too_many`, the
    Library row none ([], False).

    Row state: offline (its drive isn't connected) or missing (the folder isn't found: moved, renamed or deleted),
    whatever else; the rows are kept either way. Then scanning (an import is looking for files), importing
    (one runs and this folder has files it hasn't finished), else online. Row `waiting`: files of the folder the
    import still works through (not read yet, or read and not yet sound-checked); `unreadable`: files it couldn't read;
    `files`: the tracks the folder lists (`listed_counts`), so the files still waiting are not in it yet.
    The Library row counts both the same way (`counts` holds its entry), its unreadable files are in the list with
    its id."""
    roots = {f.id: PurePosixPath(str(f.path)) for f in folders}
    rows = []
    for f in folders:
        c = counts.get(f.id) or ImportCounts(0, 0, 0, 0)
        left = c.waiting + c.identified
        if f.kind == "library":
            rows.append({"id": f.id, "path": str(f.path), "name": folder_name(f), "kind": "library",
                         "state": "scanning" if phase == "scan" else "online", "files": listed.get(f.id, 0),
                         "waiting": left, "unreadable": c.unreadable, "crates": [], "too_many": False})
            continue
        state = (AWAY_STATE[away[f.id]] if f.id in away else "scanning" if phase == "scan"
                 else "importing" if phase is not None and left else "online")
        found = (crates or {}).get(str(f.path)) or {}
        rows.append({"id": f.id, "path": str(f.path), "name": folder_name(f), "kind": "import",
                     "state": state, "files": listed.get(f.id, 0), "waiting": left, "unreadable": c.unreadable,
                     "crates": found.get("crates", []), "too_many": found.get("too_many", False)})

    def owner(path: PurePosixPath) -> int | None:
        inside = [i for i, root in roots.items() if path.is_relative_to(root)]
        return max(inside, key=lambda i: len(roots[i].parts), default=None)

    return folder_texts({"folders": rows,
                         "unreadable": [{"folder_id": owner(PurePosixPath(str(p))), "path": str(p), "reason": reason}
                                        for p, reason in unreadable],
                         "waiting": waiting, "stopped": stopped}, home)


def beside_facts(row: Mapping, words: Mapping[str, Mapping[str, object]]) -> dict:
    """`row` with the fields of `words[fact]` put right after `fact`: a `<fact>_text` sits next to its fact (D4.2), and the
    command line's page prints in payload order. A fact the row does not have takes its words nowhere."""
    out: dict = {}
    for fact, value in row.items():
        out[fact] = value
        out.update(words.get(fact, {}))
    return out


def folder_texts(answer: Mapping, home: str) -> dict:
    """`watched_folders`' answer with its words and marks: each row's `state_text`, `tone`, `files_text`, `label_text`,
    `path_text`, `remove_text`, `too_many_text` and `crate_switches`; each unreadable file's `name` and `where_text`; and the list's `watching`,
    `unreadable_text` and Settings' `row`. `answer`: the rows and files as the facts give them (`folders`, `unreadable`,
    `waiting`, `stopped`); `home`: the home folder."""
    rows = answer["folders"]
    names = [r["name"] for r in rows]  # a name two folders have: their short paths tell them apart

    def label(r: Mapping) -> str:
        return folder_label(r["name"], r["path"], named_apart(names, r["name"]), home)

    def tone(r: Mapping) -> str | None:
        if r["state"] in ("offline", "missing"):
            return "warn"
        return None if r["state"] in ("scanning", "importing") else "good"

    shown = [{**beside_facts(r, {"path": {"path_text": short_path(r["path"], home)}, "name": {"label_text": label(r),
                                                                     "remove_text": remove_row_text(label(r)) if r["kind"] == "import" else None},
                                 "state": {"state_text": folder_state(r["kind"], r["state"], r["waiting"]), "tone": tone(r)},
                                 "files": {"files_text": files_count(r["files"])},
                                 "too_many": {"too_many_text": crates_too_many_note(len(r["crates"])) if r["too_many"] else None}}),
              "crate_switches": r["kind"] == "import" and bool(r["crates"])} for r in rows]
    imports = [r for r in rows if r["kind"] == "import"]
    first_away = next((r for r in imports if r["state"] in ("offline", "missing")), None)
    away = None if first_away is None else {"state": first_away["state"], "name": first_away["name"],
                                            "path": first_away["path"], "shared": named_apart(names, first_away["name"])}
    line = folders_row_line(away, len(imports), sum(r["files"] for r in imports), home)
    by_id = {r["id"]: r for r in rows}
    files = []
    for u in answer["unreadable"]:
        root = by_id.get(u["folder_id"])
        parts = [part for part in u["path"].split("/") if part]
        files.append(beside_facts(u, {"path": {"name": parts[-1] if parts else u["path"],
                                               "where_text": unreadable_where(u["path"], root["path"] if root else None,
                                                                              root["name"] if root else None, home)}}))
    return {**answer, "folders": shown, "unreadable": files, "watching": bool(imports),
            "unreadable_text": unreadable_label(len(files)) if files else None,
            "row": {"id": "folders", "tone": "warn" if away else "none" if not imports else "good", "line_text": line,
                    "card_tone": "default"}}


def removal_confirm(preview: Mapping, where: str | None) -> dict:
    """The question before a watched folder is removed. `preview`: `name`, `files`, `redownload`; `where`: the folder's
    short path when another watched folder has its name (the body leads with it), else None."""
    return {"title": removal_title(preview["name"]), "body": removal_body(preview["files"], preview["redownload"], where),
            "confirm_label": REMOVAL_LABEL, "tone": "danger"}


def import_status(job: Mapping, waiting: int, stopped: bool) -> dict:
    """The import card (`ImportStatus`) from the import job's facts and two counts. `job`: `running` (an import job
    runs, in any process), `job_id` (that job's id, None when none runs), `stopping` (a stop was asked and it has not
    ended), `phase`, `done`, `total` (its newest progress: None before its first), and `finished`, this process's own
    last import as `{ok, problem, message, files}` or None. `waiting`: db.import_left, the files an import would work
    through now; `stopped`: the user stopped an import (db.import_stopped_at).

    A running import shows its phase. Else files left by a stop show the stopped line. Else this process's own last import
    that was not stopped: done (its message, or the files it brought in) or, with a message and not ok, failed. Else idle.
    Continue import is offered whenever files wait and no import runs, whether or not one was stopped (a drive that
    came back leaves files waiting without a stop). `mark_tone` is the card's mark: good when done, problem when failed,
    else warn."""
    running, fin = job["running"], job["finished"]
    status = {"state": "idle", "job_id": None, "stopping": False, "phase": None, "state_text": None, "share": None,
              "waiting": waiting, "can_continue": waiting > 0 and not running, "tone": "default", "mark_tone": "warn"}
    if running:
        phase = job["phase"] or "scan"
        done, total = job["done"] or 0, job["total"] or 0
        return {**status, "state": "running", "job_id": job["job_id"], "stopping": job["stopping"], "phase": phase,
                "state_text": import_phase(phase, done, total), "share": import_share(phase, done, total)}
    if stopped and waiting > 0:
        return {**status, "state": "stopped", "state_text": import_stopped(waiting)}
    if fin and fin["problem"] != "stopped":
        if fin["ok"]:
            return {**status, "state": "done", "state_text": fin["message"] or import_done(fin["files"]),
                    "tone": "good", "mark_tone": "good"}
        if fin["message"]:
            return {**status, "state": "failed", "state_text": fin["message"], "tone": "problem", "mark_tone": "problem"}
    return status


# --- playlists ---

def _entries_by_id(state: dict) -> dict:
    """State entries by state key and by every alias (a Spotify id the entry also answers to)."""
    by_id = {}
    for k, e in state["tracks"].items():
        by_id[k] = e
        for alias in e.get("aliases") or []:
            by_id[alias] = e
    return by_id


def _spotify_row(track_id: str, t, e: dict | None, cover: Url | None, never: dict | None = None) -> dict:
    """A track of a Spotify playlist for the playlists panel: name, cover, and whether it has a file yet."""
    artist = e["artist"] if e else t.first_artist if t else ""
    title = e["title"] if e else t.title if t else track_id
    url = cover(track_id, e or {}) if cover else None
    row = {"track_id": track_id, "artist": artist, "title": title, "cover_url": url or (t.image_url if t else None),
           "downloaded": bool(e and e.get("path")), "quality": quality_class(e) if e else "missing",
           "quality_label": quality_label(e) if e else None, "never": track_id in (never or {})}
    return {**row, **playlist_track_marks(row)}


def playlist_track_marks(track: dict) -> dict:
    """What a playlist track's row shows beside its name: its quality badge (it has a file and a quality label) and,
    without the badge, its note (a song the user left out, a song with no file yet)."""
    badge = bool(track["downloaded"] and track["quality_label"])
    return {"badge": badge, "note_text": playlist_track_note(badge, bool(track.get("never")), bool(track["downloaded"]))}


def _quality_of_tracks(tracks: list, state: dict) -> dict:
    by_id = _entries_by_id(state)
    by = {q: 0 for q in QUALITIES}
    for t in tracks:
        e = by_id.get(t.key)
        by[quality_class(e) if e else "missing"] += 1
    return by


def info_dict(info) -> dict | None:
    """hint: the words of the playlist's service for a playlist it won't let Discjockey read (the page shows them
    next to a row it can't read)."""
    if info is None:
        return None
    return {"name": info.name, "owner_name": info.owner_name, "yours": info.yours,
            "collaborative": info.collaborative, "readable": info.readable, "image_url": info.image_url,
            "track_count": info.track_count, "hint": SOURCES[info.service].UNREADABLE_HINT}


# --- tidy-up: the words of the preview, the move log and the results (plan library stage 2, I5, I6) ---

RENAME_OPTION = "Rename the folder on disk too"
TIDY_YOURS_MARK = "You put this here"
TIDY_YOURS_HEADER = "You put these here"
TIDY_YOURS_CONTROL = "Put these in playlist order too"
REKORDBOX_NOTES = ["rekordbox may show the moved tracks as missing.",
                   "Its Relocate finds them again by file name: Discjockey never renames them."]
UNDO_NOTE = "You can undo this afterwards."
UNDO_WARN = ("{n} files go back to where they were. rekordbox may show them as missing again; Relocate finds them "
             "by file name.")
UNDO_WARN_ONE = ("1 file goes back to where it was. rekordbox may show it as missing again; Relocate finds it "
                 "by file name.")
UNDO_RENAME = "The folder goes back to its old name {old}, with everything in it, and the playlist is called {old} again."
FOLDER_TAKEN = "A folder called {new} is already in your Library."
FOLDER_IN_USE = "{old} is still the folder of another playlist."
# an undone rename finds `Library/{old}` taken or a playlist called {old}: tidy.py marks both `place_taken` and
# tells them apart in the detail (tidy.FOLDER_THERE, tidy.NAME_USED)
PLACE_TAKEN_FOLDER = "A folder called {old} is in your Library again."
PLACE_TAKEN_NAME = "Another playlist is called {old} now."
PLACE_TAKEN_EITHER = "A folder or another playlist is called {old} now."
BATCH_TITLES = {"tidy": "Tidy-up", "save": "Saved playlists"}


def folder_of(path: str) -> str:
    """The folder of a snapshot path relative to `Library/`: `Library/F/x` -> `F`, `Library/x` -> `` (the Library)."""
    return path.removeprefix("Library/").rpartition("/")[0]


def _rel(path: str) -> str:
    return path.removeprefix("Library/")


def skip_text(reason: str | None, detail: str | None, *, to: str, old: str | None = None,
              new: str | None = None, frm: str | None = None) -> str:
    """The words for a skip reason. `to` is the target folder (relative to `Library/`); a folder move passes the
    folder's `old` and `new` names (an undo's `old` is where it goes back to, `new` the name it has now) and `frm`,
    the folder it leaves. A refused folder rename carries `rename_offer`'s code in `detail` (`tidy.OFFER_SKIP`),
    worded here."""
    if frm is not None and detail == "folder_taken":
        return FOLDER_TAKEN.format(new=to)
    if frm is not None and detail == "folder_in_use":
        return FOLDER_IN_USE.format(old=frm)
    if reason == "offline":
        return "Offline, skipped"
    if reason == "not_found":
        return "Not where Discjockey last saw it"
    if reason == "name_taken":
        return f"A file with this name is already in {library_place(to)}"
    if reason == "in_place":
        return "Nothing to move: the playlist order doesn't put it anywhere else now"
    if reason == "changed":
        return "Changed since the list was shown"
    if reason == "failed":
        return f"Couldn't move it: {detail}" if detail else "Couldn't move it"
    if reason == "stopped":
        return "Not moved: the moves were stopped first"
    if reason == "moved_on":
        return f"The folder {new} isn't there any more" if new is not None else "Moved or changed since"
    if reason == "place_taken":
        if old is None:
            return "Another file is in its old place now"
        return {"folder_there": PLACE_TAKEN_FOLDER, "name_used": PLACE_TAKEN_NAME}.get(
            detail or "", PLACE_TAKEN_EITHER).format(old=old)
    if reason == "playlist_renamed":
        return f"The playlist isn't called {new} any more"
    return "Not moved"


def _ends(kind: str, src: str, dst: str) -> tuple[str, str, str | None, str | None]:
    """(from, to, old, new) of a move for the words: folders for a file, the folder names for a folder move (old and
    new as an undo has them: where it goes back to, the name it has now)."""
    if kind == "folder":
        return _rel(src), _rel(dst), _rel(dst), _rel(src)
    return folder_of(src), folder_of(dst), None, None


def _skip_words(kind: str, src: str, dst: str, reason: str | None, detail: str | None) -> str:
    frm, to, old, new = _ends(kind, src, dst)
    return skip_text(reason, detail, to=to, old=old, new=new, frm=frm if kind == "folder" else None)


def tidy_row(row: TidyRow, e: dict, cover: Url | None = None, by_rename: str | None = None) -> dict:
    """One row of the tidy preview (I5 `TidyRowJSON`). `yours`: placed by the user or by an import."""
    frm, to = folder_of(row.src), folder_of(row.dst)
    yours = row.placed_by in ("user", "import")
    return {**track_row(row.track_id, e, cover), "key": fmt_id("file", row.file_id), "file_id": row.file_id,
            "from": frm, "to": to, "from_text": library_place(frm), "to_text": library_place(to),
            "from_path": row.src, "placed_by": row.placed_by, "ticked": row.ticked, "yours": yours,
            "group": tidy_group(yours, row.skip is not None),
            "skip": {"reason": row.skip, "text": skip_text(row.skip, None, to=to)} if row.skip else None,
            "by_rename": by_rename}


def tidy_group(yours: bool, skipped: bool) -> str:
    """The group of the tidy list a row is in: `skipped` (it can't be moved) whatever `yours` says, else `yours` (the person
    put it there), else `main` (it moves by default)."""
    return "skipped" if skipped else "yours" if yours else "main"


def tidy_item(row: TidyRow) -> dict:
    """One file of a tidy-up as a plan holds it (`TidyItem`): the id the command line names it by, where it is and the
    folder it goes to. The one maker of both sides of a plan's binding: the dry run's items and the items a run
    finds now, so a file whose target folder changed since the plan is no longer the same item."""
    return {"key": fmt_id("file", row.file_id), "file_id": row.file_id, "from_path": row.src, "to": folder_of(row.dst)}


def tidy_pairs(items: Iterable[Mapping]) -> list[tuple[str, str, int]]:
    """The routes of `items` (each has `from` and `to`, and `n` files, default 1) as `(from, to, files)`, one route once, in
    the order they first appear; a route of no file is left out. What `words.tidy_count` says a tidy-up or a save moves."""
    routes: dict[tuple[str, str], int] = {}
    for item in items:
        route = (item["from"], item["to"])
        routes[route] = routes.get(route, 0) + item.get("n", 1)
    return [(frm, to, n) for (frm, to), n in routes.items() if n > 0]


def yours_movable(every: Sequence[Mapping]) -> int:
    """How many of the rows out of place the user put where they are (`yours`) can be moved (have no `skip`)."""
    return sum(1 for r in every if r["yours"] and not r["skip"])


def tidy_facts(every: Sequence[Mapping], shown: Sequence[Mapping], selected: bool, movable_yours: int) -> dict:
    """What the tidy preview says of its rows beyond each row's own fields (`every`: every row out of place, `shown`: the
    rows listed, the chosen ones when `selected`). `tickable`: the shown rows that can be ticked; `count_text`: the line
    over the files the tidy-up moves, the rows ticked by default (a selection: the chosen rows that can move); `empty` /
    `empty_text`: the sentence shown instead of the list when no row is out of place, or only `yours` rows are left
    (they are not ticked, but the button stays usable); both of every row, whatever is shown. `movable_yours`:
    `yours_movable(every)`, which the caller has already."""
    if not every:
        empty = TIDY_EMPTY
    elif not any(r["ticked"] for r in every) and movable_yours:
        empty = tidy_only_yours(movable_yours)
    else:
        empty = None
    moving = [r for r in shown if not r["skip"] and (selected or r["ticked"])]
    return {"tickable": sum(1 for r in shown if not r["skip"]), "count_text": tidy_count(tidy_pairs(moving)),
            "empty": empty is not None, "empty_text": empty}


def tidy_preview(rows: list[TidyRow], state: dict, cover: Url | None = None,
                 chosen: Collection[int] | None = None) -> dict:
    """The "Tidy up files" preview. Rows ticked by default are those a tidy-up moves for sure; `yours` rows
    (the user's own placement) are listed apart, with one control that ticks them all (plan P1). With `chosen` (file
    ids: a selection of the command line's `tidy run`) `rows` lists only those rows, `ticked` counts them and `items`
    holds one per row, the dry run's plan; `empty` and `yours` are still those of every row. `tickable`: the shown rows
    that can be ticked; `count_text`: what the tidy-up moves, the default-ticked rows (with `chosen` the chosen rows that
    can move), null when none."""
    every = [tidy_row(r, state["tracks"][r.track_id], cover) for r in rows]
    yours = sum(1 for r in every if r["yours"])
    movable = yours_movable(every)
    shown = every if chosen is None else [r for r in every if r["file_id"] in chosen]
    out = {"rows": shown, "ticked": sum(1 for r in shown if r["ticked"]),
           **tidy_facts(every, shown, chosen is not None, movable),
           "rekordbox": list(REKORDBOX_NOTES), "undo_note": UNDO_NOTE,
           "yours": {"count": yours, "movable": movable, "mark": TIDY_YOURS_MARK,
                     "header": TIDY_YOURS_HEADER, "control": TIDY_YOURS_CONTROL} if yours else None}
    if chosen is not None:
        out["items"] = [tidy_item(r) for r in rows if r.file_id in chosen]
    return out


def batch_title(b: BatchRow, undone_title: str | None = None) -> str:
    """"Tidy-up", "Saved playlists", "Renamed A to B", "Undo of: <the title of the batch it undid>" (`undone_title`;
    "Undo" when it isn't known)."""
    if b.started_by == "rename":
        about = b.about
        return f"Renamed {about['from']} to {about['to']}" if about else "Renamed a folder"
    if b.started_by == "undo":
        return f"Undo of: {undone_title}" if undone_title else "Undo"
    return BATCH_TITLES.get(b.started_by, "Moves")


def moves_summary(moved: int, skipped: int) -> str:
    text = plural(moved, "1 file moved", "{n} files moved")
    return f"{text} · {skipped} not moved" if skipped else text


def batch_undo(moved: int, skipped: int, undoable: int) -> dict:
    """What a batch of the move log says of its Undo: `summary`, `undo_text` (the summary, or "Nothing left to undo" when
    no move can go back) and the button's gate (`blocked`, `blocked_text`)."""
    summary = moves_summary(moved, skipped)
    return {"summary": summary, "undo_text": summary if undoable else NOTHING_TO_UNDO, "blocked": not undoable,
            "blocked_text": undo_blocked(undoable > 0)}


def move_batches(rows: list[BatchRow], total: int, today: date, titles: Mapping[int, str] | None = None) -> dict:
    """`titles`: batch id -> title for undone batches that are not among `rows` (older than the 20 listed). `today`: the day
    `when_text` counts from. Each batch says what Undo can do: `undo_text` is its
    summary, or "Nothing left to undo" when no move can go back, which also blocks the button (`blocked_text`)."""
    by_id = {b.id: b for b in rows}

    def title(b: BatchRow) -> str:
        if b.started_by != "undo":
            return batch_title(b)
        target = by_id.get(b.undoes)
        return batch_title(b, title(target) if target else (titles or {}).get(b.undoes))

    def batch(b: BatchRow) -> dict:
        return {"id": b.id, "at": b.started, "when_text": run_when(b.started, today), "title": title(b),
                "moved": b.moved, "skipped": b.skipped, "undoable": b.undoable, "undone_by": b.undone_by,
                **batch_undo(b.moved, b.skipped, b.undoable)}

    return {"batches": [batch(b) for b in rows], "total": total}


def aiff_batch_row(b: AiffBatchRow) -> dict:
    """An AIFF batch as `HubApi.batches` lists it (the console's own key names, plus the typed `id`, `via`: where it
    started, and `scope`: what was picked)."""
    c = b.counts
    return {"id": f"aiff:{b.id}", "kind": "aiff", "batch": b.id, "what": b.kind, "started_by": b.started_by,
            "state": b.state, "stop_reason": b.stop_reason, "started": b.started, "ended": b.ended,
            "total": sum(c.values()), "done": c["done"], "skipped": c["skipped"], "failed": c["failed"],
            "planned": c["planned"], "undone": c["undone"], "backup": b.backup, "undone_by": None, "via": b.via,
            "scope": b.scope}


def moves_batch_row(b: BatchRow, title: str, planned: int) -> dict:
    """A move batch as `HubApi.batches` lists it: the same keys as an AIFF batch's (`what` is its title, `done` the files
    moved, `failed` and `undone` 0: a move is done, skipped or planned, and an undo is a batch of its own, `undone_by`)."""
    return {"id": f"moves:{b.id}", "kind": "moves", "batch": b.id, "what": title, "started_by": b.started_by,
            "state": "done" if b.finished else "running", "stop_reason": None, "started": b.started,
            "ended": b.finished, "total": b.moved + b.skipped + planned, "done": b.moved, "skipped": b.skipped,
            "failed": 0, "planned": planned, "undone": 0, "backup": None,
            "undone_by": None if b.undone_by is None else f"moves:{b.undone_by}", "via": b.via, "scope": None}


def batch_moves(moves: list[MoveRow]) -> list[dict]:
    """A move batch's moves as the records keep them (`seq`, `kind`, `label`, `src`, `dst`, `state`, `reason`, `detail`,
    `files`), with `text`: why a move that was not made was not (null for the others)."""
    return [{"seq": m.seq, "kind": m.kind, "label": m.label, "src": m.src, "dst": m.dst, "state": m.state,
             "reason": m.reason, "detail": m.detail, "files": m.files,
             "text": _skip_words(m.kind, m.src, m.dst, m.reason, m.detail) if m.state == "skipped" else None}
            for m in moves]


def skip_tone(move: Mapping) -> str:
    """The colour of a move that was not made: `problem` when it failed, else `warn` (it was held back, not broken)."""
    return "problem" if move["reason"] == "failed" else "warn"


def _skipped_move(label: str, frm: str, to: str, reason: str, text: str) -> dict:
    """A `SkippedMove`: the one maker of the three places that say a move was not made."""
    move = {"label": label, "from": frm, "to": to, "reason": reason, "text": text}
    return {**move, "tone": skip_tone(move)}


def _skipped_item(m: MoveRow) -> dict:
    frm, to, _, _ = _ends(m.kind, m.src, m.dst)
    return _skipped_move(m.label, frm, to, m.reason, _skip_words(m.kind, m.src, m.dst, m.reason, m.detail))


def tidy_left(item: Mapping, label: str) -> dict:
    """The `SkippedMove` of a planned file (`tidy_item`) that a run with a plan did not move because its answer is
    another now: `changed`, with the folders the plan saw."""
    to = item["to"]
    return _skipped_move(label, folder_of(item["from_path"]), to, "changed", skip_text("changed", None, to=to))


def batch_result(r: BatchResult, title: str, left: Sequence[Mapping] = ()) -> dict:
    """What a finished batch tells the page: "Moved 3 files." (undo: "... back."), then "2 not moved:" and the list.
    `left` are the moves a run with a plan never made (`tidy_left`): they follow the batch's own skipped moves and are
    counted with them."""
    back = " back" if r.started_by == "undo" else ""
    headline = plural(r.moved, f"Moved 1 file{back}.", "Moved {n} files" + back + ".")
    skipped = [_skipped_item(m) for m in r.skipped] + [dict(m) for m in left]
    if skipped:
        headline += f" {len(skipped)} not moved:"
    return {"batch_id": r.batch_id, "title": title, "moved": r.moved, "headline": headline,
            "skipped": skipped, "stopped": r.stopped, "undo_blocked_text": undo_blocked(r.batch_id is not None)}


def undo_blocked(may: bool) -> str | None:
    """Why the result's Undo is off: null when it may run (`may`), else "Nothing left to undo"."""
    return None if may else NOTHING_TO_UNDO


def save_outcome(batches: Sequence[Mapping]) -> dict:
    """What a save's `BatchResult`s add up to, for the page that tells the result: `moved` the files moved over all of them,
    `moves_skipped` every batch's skipped moves in batch order, and where Undo goes: `undo_batch` the one batch that moved
    files, `undo_list` when more than one did (Undo then opens Recent moves), else `undo_blocked_text` says why Undo is off.
    A batch with no id, or in which nothing moved, has nothing to undo."""
    undoable = [b["batch_id"] for b in batches if b["batch_id"] is not None and b["moved"] > 0]
    return {"moved": sum(b["moved"] for b in batches), "moves_skipped": [m for b in batches for m in b["skipped"]],
            "undo_batch": undoable[0] if len(undoable) == 1 else None, "undo_list": len(undoable) > 1,
            "undo_blocked_text": undo_blocked(bool(undoable))}


def chosen_count(items: Mapping[str, Mapping], keys: Sequence[str]) -> str | None:
    """The line over what a save moves: the chosen `keys` of the save question's `items` (`save_items`, by key), a folder
    rename as one route of all the files it carries, a file move as one file. Null when nothing moves."""
    return tidy_count(tidy_pairs({"from": i["from"], "to": i["to"], "n": i["files"] if i["kind"] == "rename" else 1}
                                 for i in (items[k] for k in keys)))


def undo_counts(rows: list[dict]) -> tuple[int, int]:
    """(rows that go back, rows that can't: `skip` set) of an undo's rows."""
    skipped = sum(1 for r in rows if r["skip"] is not None)
    return len(rows) - skipped, skipped


def undo_texts(going: int, moving: int) -> dict:
    """The undo preview's words that follow its counts: `nothing_left_text` when no row goes back (`going` rows, `moving`
    files), else the confirm button over the `moving` files."""
    return {"nothing_left_text": undo_blocked(going > 0), "confirm_text": undo_confirm(moving)}


def undo_preview(batch: BatchRow, moves: list[PlannedMove], files: Iterable[str] = (),
                 title: str | None = None) -> dict:
    """What an undo would do (`moves` as `tidy.undo_preview` plans them, some already skipped with a reason).
    `files` are the snapshot paths on disk: a folder move carries every file under the folder it moves back.
    A row is `kind` "file" or "folder"; a folder row has `files`, how many files are in it now (else the count
    the move carried), a file row has `files` null. A batch undone already (`BatchRow.undone_already`) says which undo
    did it, `undone_by`."""
    on_disk = list(files)
    rows = []
    for m in moves:
        frm, to, _, _ = _ends(m.kind, m.src, m.dst)
        reason, detail = m.skip or (None, None)
        inside = sum(1 for f in on_disk if f.startswith(f"{m.src}/")) if m.kind == "folder" else 0
        rows.append({"label": m.label, "kind": m.kind, "from": frm, "to": to,
                     "from_text": library_place(frm), "to_text": library_place(to),
                     "name_text": undo_row_name(m.label, m.kind),
                     "files": (inside or m.files) if m.kind == "folder" else None,
                     "skip": {"reason": reason, "text": _skip_words(m.kind, m.src, m.dst, reason, detail)}
                     if reason else None})
    running = [m for m, r in zip(moves, rows) if r["skip"] is None]
    # a folder's files sit under its current name, `src`
    moving = sum(1 if m.kind == "file" else r["files"] or 0 for m, r in zip(moves, rows) if r["skip"] is None)
    warning = [plural(moving, UNDO_WARN_ONE, UNDO_WARN)] if moving else []
    folder = next((m for m in running if m.kind == "folder"), None)
    if folder is not None:
        warning.append(UNDO_RENAME.format(old=_rel(folder.dst)))
    going, skipped = undo_counts(rows)
    answer = {"batch_id": batch.id, "title": title if title is not None else batch_title(batch), "rows": rows,
              "moving": moving, "warning": warning, "nothing_left": going == 0, "going": going, "skipped": skipped,
              "going_text": undo_going(going, len(rows)), **undo_texts(going, moving)}
    if (by := batch.undone_already) is not None:
        answer["undone_by"] = by
    return answer


LIKED_MUSIC_SETTING = "read_liked_music"  # settings.json's key of the Liked music choice (a row's `needs_setting`)


def playlists(loaded: pf.Loaded, tracks_by_id: dict, infos: dict, state: dict, cover: Url | None = None, *,
              liked_music_on: bool = False) -> dict:
    """The playlist page. `liked_music_on`: Settings' Liked music choice is on and can be read; a listed Liked music
    line while it is not says so in `needs_setting` (the choice's settings.json key), else null."""
    rows = []
    for i, r in enumerate(loaded.rows, start=1):
        tracks = tracks_by_id.get(r.ref)
        info = infos.get(r.ref)
        rows.append({"place": i, "folder": r.folder, "link": r.link, "playlist_id": r.ref,
                     "service": r.service, "service_name": PLAYLIST_SERVICES[r.service], "enabled": r.enabled,
                     "info": info_dict(info), "needs_setting": None if r.ref != pf.LIKED_MUSIC_REF or liked_music_on
                     else LIKED_MUSIC_SETTING,
                     "tracks": len(tracks) if tracks is not None else (info.track_count if info else None),
                     # a playlist not read yet (a switched-off one is never read) has no songs to count: all zeros, the
                     # page's ByQuality, never null (the row's quality bar and "n of m lossless" read it)
                     "quality": _quality_of_tracks(tracks or [], state)})
    by_id = _entries_by_id(state)
    overlap = [{**_spotify_row(t.key, t, by_id.get(t.key), cover, state.get("never")), "folders": folders,
                "lands_in": lands}
               for t, folders, lands in pf.overlaps(loaded.rows, tracks_by_id)]
    return {"version": loaded.version, "problem": loaded.problem, "rows": [{**r, **playlist_row_lines(r)} for r in rows],
            "overlaps": overlap, "overlap_count": len(overlap), "overlap_unit": overlap_unit(len(overlap)),
            "overlap_text": overlap_text(len(overlap)), "overlap_cards": overlap_cards(overlap, rows),
            "rows_text": playlists_count(len(rows)), "empty": None if loaded.rows else "no_playlists",
            "tidy": {"waiting": out_of_place(state) if rows else 0, "blocked": not rows,
                     "blocked_text": None if rows else TIDY_NO_PLAYLISTS}}


def playlist_info(row: Mapping) -> dict:
    """The line of a row (or an added playlist) while it is switched on, with its colour: `problem` only when the line
    is the service's hint for a playlist it won't show (and no Settings choice is missing), else `muted`."""
    info = row.get("info")
    unreadable = not row.get("needs_setting") and info is not None and not info["readable"]
    return {"info_text": playlist_info_line(row), "info_tone": "problem" if unreadable else "muted"}


def playlist_setup(row: Mapping) -> dict:
    """Setup's line for a saved row and its colour: muted while it is switched off, else the row's own."""
    tone = playlist_info(row)["info_tone"] if row["enabled"] else "muted"
    return {"setup_text": playlist_setup_line(row), "setup_tone": tone}


def playlist_row_lines(row: dict) -> dict:
    """The words of one built Playlists row: its info and Setup lines with their colours, its lossless text and the
    question before it leaves the list (its files stay in the saved folder, `row["folder"]`)."""
    return {**playlist_info(row), **playlist_setup(row), "off_text": PLAYLIST_OFF_LINE,
            "lossless_text": playlist_lossless(row["quality"]), "remove_confirm": playlist_remove_confirm(row["folder"])}


def playlist_remove_confirm(folder: str) -> dict:
    """The question before a saved row leaves the list: its files stay in `folder`, the folder the list has saved."""
    return {"title": PLAYLIST_REMOVE_TITLE, "body": playlist_remove_body(folder), "confirm_label": PLAYLIST_REMOVE_LABEL,
            "tone": "danger"}


def found_line(added: Mapping) -> str:
    """The found card's line of an added playlist: its service, its owner and its track count, which is
    `info.track_count` when the service gave one, else the `tracks` the read found."""
    info = added.get("info")
    count = info["track_count"] if info and info["track_count"] is not None else added.get("tracks")
    return playlist_found_line(added["service_name"], playlist_owner(info) if info else "", count)


def read_line(playlist_id: str) -> str:
    """What reading the found playlist takes: Liked music is read through the YouTube login."""
    return playlist_read_line(playlist_id == pf.LIKED_MUSIC_REF)


def added_playlist(added: dict) -> dict:
    """`api.add_playlist`'s answer with the words of the found card and of the new row: the row's line and colour (as a
    switched-on row of the list says it) and what it says switched off, the card's line and what reading it takes."""
    return {**added, **playlist_info(added), "off_text": PLAYLIST_OFF_LINE, "found_text": found_line(added),
            "read_text": read_line(added["playlist_id"])}


def overlap_cards(overlaps: list[dict], rows: list[dict]) -> list[dict]:
    """The overlaps by the playlist that loses them: a track is lost by every folder it is in but the one it lands in.
    One card per losing playlist, in list order (a folder that is not a row last), each with the folders its tracks
    land in (list order, with how many) and whether that is more than one."""
    order = {r["folder"]: i for i, r in enumerate(rows)}
    rank = lambda folder: order.get(folder, len(rows))  # noqa: E731
    lost: dict[str, list[dict]] = {}
    for o in overlaps:
        for folder in o["folders"]:
            if folder != o["lands_in"]:
                lost.setdefault(folder, []).append(o)
    cards = []
    for folder in sorted(lost, key=rank):
        counts: dict[str, int] = {}
        for o in lost[folder]:
            counts[o["lands_in"]] = counts.get(o["lands_in"], 0) + 1
        go_to = [{"to": to, "count": n} for to, n in sorted(counts.items(), key=lambda kv: rank(kv[0]))]
        cards.append({"folder": folder, "go_to": go_to, "tracks": lost[folder], "split": len(go_to) > 1,
                      "hint_text": overlap_hint(go_to)})
    return cards


# tidy.rename_offer(old, new, rows, library_dirs, *, pairs): None, or a reason code
RenameOffer = Callable[..., "str | None"]


RENAME_DETAIL = "One folder move instead of {n} file moves."
RENAME_DETAIL_ONE = "One folder move instead of 1 file move."
RENAME_DETAIL_ALL = "One folder move carries every file in the folder: {files}, {songs} this change moves."


def _rename_items(pairs: list[tuple[str, str]], rows: list, files: list[str], library_dirs: Collection[str],
                  rename_offer: RenameOffer, moving: Sequence[TidyRow] | None = None) -> list[dict]:
    """The on-disk folder renames this save could do, with the files each would carry along: every file in the
    folder (`files`), which can be more than the songs the change moves (`moving`, the tidy rows: a file of no playlist
    song, one in not_lossless/), and the move batch of the rename counts all of them. `pairs` go to the offer
    as well (all renames of the change), so what is offered is never refused when it runs. A folder that isn't in
    the Library (`no_folder`) has nothing to rename and is left out. Without `moving` the detail counts the files only."""
    items = []
    for was, now in pairs:
        why = rename_offer(was, now, rows, library_dirs, pairs=pairs)
        if why == "no_folder":
            continue
        n = sum(1 for f in files if fold(f).startswith(fold(f"Library/{was}/")))  # the rename finds it case-blind too
        text = {"folder_taken": FOLDER_TAKEN.format(new=now), "folder_in_use": FOLDER_IN_USE.format(old=was)}
        songs = None if moving is None else sum(1 for r in moving if _by_rename(r, pairs) == was)
        detail = (plural(n, RENAME_DETAIL_ONE, RENAME_DETAIL) if songs in (None, n)
                  else RENAME_DETAIL_ALL.format(files=plural(n, "1 file", "{n} files"),
                                                      songs=plural(songs, "1 of them is a song", "{n} of them are songs")))
        items.append({"from": was, "to": now, "files": n, "files_text": files_count(n), "offered": why is None,
                      "why_not": None if why is None else text.get(why), "option": RENAME_OPTION, "detail": detail,
                      "name_text": undo_row_name(was, "folder")})
    return items


def save_items(answer: Mapping) -> list[dict]:
    """Every choice the save question offers, from a change preview `answer` (`playlist_change`'s, with its `tidy` and
    `renames`), each with the id the command line names it by (`ChangePreview.items`): first the folder renames that are
    offered (`rename:<old folder>`, in their order), then the files that can move (`file:<id>`, in row order). A rename
    that is not offered and a row that cannot move have nothing to choose, so they are no items. A move carries the
    row's own fields (`ticked`: whether the window ticks it, `by_rename`: the old folder whose rename on disk would carry
    it); a rename carries `files`, how many it carries, so a rename that carries more files now than its dry run showed
    is no longer the same item."""
    items = [{"key": f"rename:{r['from']}", "kind": "rename", "from": r["from"], "to": r["to"], "file_id": None,
              "from_path": None, "ticked": True, "by_rename": None, "files": r["files"]}
             for r in answer["renames"] if r["offered"]]
    rows = answer["tidy"]["rows"] if answer["tidy"] else []
    return items + [{"key": fmt_id("file", r["file_id"]), "kind": "move", "from": r["from"], "to": r["to"],
                     "file_id": r["file_id"], "from_path": r["from_path"], "ticked": r["ticked"],
                     "by_rename": r["by_rename"], "files": None}
                    for r in rows if r["skip"] is None]


def skipped_item(item: Mapping) -> dict:
    """The `SkippedMove` of a chosen offer (`save_items`' item) whose answer is another by the time it would run:
    `changed`. The folder's name for a rename, the file's for a move; where the offer said it was and would go."""
    label = item["from"] if item["kind"] == "rename" else PurePosixPath(item["from_path"]).name
    return _skipped_move(label, item["from"], item["to"], "changed", skip_text("changed", None, to=item["to"]))


def _by_rename(row: TidyRow, pairs: list[tuple[str, str]]) -> str | None:
    """The old folder name whose rename on disk would put this row's file at its target, else None."""
    src, dst = fold(row.src), fold(row.dst)
    for was, now in pairs:
        prefix = fold(f"Library/{was}/")
        if src.startswith(prefix) and dst == fold(f"Library/{now}/") + src[len(prefix):]:
            return was
    return None


def _playlist_line(r: pf.Row) -> dict:
    """A playlists.txt row as the change preview's `PlaylistLine`."""
    return {"folder": r.folder, "link": r.link, "enabled": r.enabled}


def playlist_change(old: list, new: list, tracks_by_id: dict, state: dict, files: list[str], today: date,
                    money: dict | None, cover: Url | None = None, *, library_dirs: Collection[str],
                    rename_offer: RenameOffer, before: dict[str, str], after: dict[str, str],
                    written: pf.Row | None = None) -> dict:
    """"What this change does", for unsaved edits of the playlist page. The api passes `before` and `after` (key ->
    folder under `old` and under `new`, `pf.placement`: worked out once for the whole answer), `written` (the row the
    change `op` wrote, `pf.written`; none for a draft), the folders of `Library/` and `tidy.rename_offer`, so this stays
    pure."""
    c = pf.preview_change(old, new, tracks_by_id, state, files, today, before=before, after=after)
    retargeted = {k: folder for k, _, folder in pf.changed(before, after)}
    tidy_list = tidy_rows(state, after, only=retargeted) if retargeted else []
    renames = pf.renames(old, new)
    rename_items = _rename_items(renames, new, files, library_dirs, rename_offer, tidy_list)
    folders = list(dict.fromkeys([r.folder for r in new + old if r.folder in c.before or r.folder in c.after] +
                                 sorted(set(c.before) | set(c.after), key=fold)))
    tracks = state["tracks"]
    spotify = {t.key: t for ts in tracks_by_id.values() for t in ts}

    def spotify_track(k: str):
        return next((spotify[i] for i in [k, *((tracks.get(k) or {}).get("aliases") or [])] if i in spotify), None)

    shown = {r.track_id for r in tidy_list}
    # a file on the tidy list (even one that can't move) is not also a track "without a file"
    kept = [(k, frm, to) for k, frm, to in c.reroutes if k not in shown]
    reroutes = [{**_spotify_row(k, spotify_track(k), tracks.get(k), cover, state.get("never")), "from": frm, "to": to}
                for k, frm, to in kept]
    renamed = set(renames)
    # a playlist switched off by this edit, also one whose songs were never read (then nothing is counted as stopped)
    was_on = {r.ref for r in old if r.enabled and r.ref is not None}
    turned_off = any(not r.enabled and r.ref in was_on for r in new)
    pairs = {(frm, to) for k, frm, to in [m for m in c.moves if m[0] in shown] + kept}
    days = (1 if c.new else 0) if money is None else days_to_load(len(c.new), money["remaining"], money["limit"])
    save_head = save_headline(len(tidy_list))
    if pairs and renamed and pairs <= renamed:
        kind = "rename"
        headline = save_head if tidy_list else rename_headline(len(reroutes))
    elif tidy_list:
        kind, headline = "moves", save_head
    elif reroutes:
        kind = "reroute"
        headline = reroute_headline(len(reroutes), next(iter(pairs)) if len(pairs) == 1 else None)
    elif c.new:
        kind, headline = "add", add_headline(len(c.new), days)
    elif c.stopped or turned_off:
        kind, headline = "switch_off", SWITCH_OFF_HEADLINE
    elif c.unknown:
        kind, headline = "unknown", UNKNOWN_HEADLINE
    else:
        kind, headline = "none", NO_CHANGE_HEADLINE
    checklist = [check_downloads(len(c.new)) if c.new else CHECK_NO_DOWNLOADS, CHECK_NOTHING_DELETED,
                 *([CHECK_CHOICE, CHECK_UNDO] if kind in ("moves", "rename") else [CHECK_NEXT_SYNC])]
    tidy = {"headline": save_head, "rows": [tidy_row(r, tracks[r.track_id], cover, _by_rename(r, renames))
                                            for r in tidy_list],
            "rekordbox": list(REKORDBOX_NOTES), "undo_note": UNDO_NOTE} if tidy_list else None
    lines = [_playlist_line(r) for r in new]
    folder_rows = change_folders([{"folder": f, "before": c.before.get(f, 0), "after": c.after.get(f, 0)}
                                  for f in folders], lines)
    return {"kind": kind, "headline": headline, "folders": folder_rows,
            "folders_text": folders_change(sum(1 for f in folder_rows if f["shown"])),
            "tidy": tidy, "renames": rename_items, "routes": move_routes(reroutes),
            "reroutes_text": tracks_move(len(reroutes)), "new_downloads": len(c.new), "days": days,
            "stopped": len(c.stopped), "unknown": c.unknown, "unknown_text": unknown_text(c.unknown),
            "checklist": checklist, "checklist_text": checklist_text(checklist), "lines": lines,
            "changed": None if written is None else _playlist_line(written)}


def change_folders(folders: list[dict], lines: list[dict]) -> list[dict]:
    """A change's folders with `delta` (after - before) and `shown`: whether the change is one to show. A folder whose
    count stays is none, and neither is the folder of a playlist that is switched off in `lines`: the engine counts a
    folder's songs by the playlists that are on, so it always "loses" them all, but its files go nowhere (issue 38)."""
    off = {fold(line["folder"]) for line in lines if not line["enabled"]}
    return [{**f, "delta": f["after"] - f["before"],
             "shown": f["after"] != f["before"] and fold(f["folder"]) not in off} for f in folders]


def move_routes(reroutes: list[dict]) -> list[dict]:
    """The tracks that land in another folder later, grouped by route (from, to), the biggest route first, equal ones in
    the order the reroutes came in."""
    routes: dict[tuple[str, str], list[dict]] = {}
    for r in reroutes:
        routes.setdefault((r["from"], r["to"]), []).append(r)
    return [{"from": frm, "to": to, "tracks": tracks}
            for (frm, to), tracks in sorted(routes.items(), key=lambda kv: -len(kv[1]))]


# --- Setup (phase 6, V6.11) ---

SETUP_STEP_ORDER = ("music", "existing", "tools", "spotify", "downloads", "playlists")  # `SetupStepId`
OPTIONAL_STEPS = ("existing",)  # never required: they block nothing and lock nothing


def setup_done(status: Mapping) -> dict[str, bool]:
    """Which Setup steps are done, from `setup_status`'s facts (`music`, `tools`, `spotify_state` (the state of
    `spotify`), `qobuz`, `qobuz_skipped`, `existing`, `playlists`): the music folder is there, a folder is watched or the step was skipped, every program is
    found, Spotify is connected or left out (`spotify_view`'s states: one rule for Setup and Settings, so a saved login
    without a Client ID is connected, and "I don't use Spotify" is not done while a switched-on playlists.txt line is
    Spotify's), Qobuz is signed in or left out."""
    return {"music": status["music"]["state"] == "ok", "existing": bool(status["existing"]),
            "tools": all(status["tools"].values()),
            "spotify": status["spotify_state"] in SPOTIFY_DONE_STATES,
            "downloads": status["qobuz"] or status["qobuz_skipped"], "playlists": status["playlists"]}


def setup_spotify_card(state: str, skipped: bool) -> dict:
    """What Setup's Spotify card needs of the state beside `setup_done`: `tone` of the line's mark (`good` once connected,
    else `none`: a step still to do is not a problem in Setup, where Settings' mark is `problem`) and `can_skip` (the
    "I don't use Spotify" link is offered until Spotify is connected or was already left out). `state`: `spotify_view`'s;
    `skipped`: the choice itself, which stays set while a Spotify playlist needs the login."""
    return {"tone": "good" if state == "connected" else "none", "can_skip": state != "connected" and not skipped}


def setup_set_up(status: Mapping) -> list[str]:
    """The Setup steps whose card is framed `good`: the thing itself is set up, not merely left out or skipped. Music: the
    folder is there; Your existing music: a folder is watched; Spotify: a login is saved. The other cards have no frame.
    `status`: `music`, `import_folders` and `spotify_login`, as `setup_status` says them. (Settings' Spotify card is
    `problem` while it is not set up: there it is a state to fix, in Setup it is a step still to do.)"""
    return [step for step, set_up in (("music", status["music"]["state"] == "ok"),
                                      ("existing", status["import_folders"] > 0),
                                      ("spotify", bool(status["spotify_login"]))) if set_up]


def setup_steps(done: Mapping[str, bool], set_up: Collection[str] = ()) -> list[dict]:
    """Setup's six steps with where each stands (`done`: step -> done, as `setup_done` says it; `set_up`: the steps whose
    card is `good`, as `setup_set_up` says them). Reachable: with no music folder only that step; then the done steps, every
    optional step and the steps up to the first required one not done. Continue is blocked on a required step that is not
    done (`blocked_text` says why); it is the filled button once it is not blocked, and on an optional step only once the
    step is done."""
    first_open = next((i for i, k in enumerate(SETUP_STEP_ORDER) if not done[k] and k not in OPTIONAL_STEPS), None)
    rows = []
    for i, step in enumerate(SETUP_STEP_ORDER):
        optional = step in OPTIONAL_STEPS
        blocked = not optional and not done[step]
        rows.append({
            "id": step, "done": done[step], "optional": optional,
            "reachable": step == "music" if not done["music"]
            else optional or done[step] or first_open is None or i <= first_open,
            "blocked": blocked, "blocked_text": setup_step_blocked(step) if blocked else None,
            "continue_filled": not blocked and (not optional or done[step]),
            "card_tone": "good" if step in set_up else "default"})
    return rows


# --- The music folder (phase 6, V6.11) ---

def music_status(state: str, path: str | None, suggested: str, home: str) -> dict:
    """`MusicStatus`: the folder's state and path, `ready` (chosen and there), `path_text` (the path as the page says
    it, `~` for the home folder; null while no path) and `suggested_text` (the same for the suggested folder)."""
    return {"state": state, "path": path, "path_text": short_path(path, home) if path is not None else None,
            "suggested": suggested, "suggested_text": short_path(suggested, home), "ready": state == "ok"}


def closes_window(path: str, open_path: str | None) -> bool:
    """Whether using `path` as the music folder closes the window: this process has a music folder open (`open_path`) and
    it is another one. The one place that decides it (`music_confirm` asks, `HubApi.set_music_folder` closes)."""
    return open_path is not None and path != open_path


# the tone of the line under a usable folder, by what it holds (`words.FOLDER_CHECK_LINES` says it)
FOLDER_LINE_TONES = {"new": "good", "empty": "good", "discjockey_library": "good", "other_files": "warn"}


def folder_line(check: Mapping) -> dict:
    """`line_text` and `line_tone` of a `FolderCheck`: the one line under the folder. A usable folder says what it holds;
    one that cannot be used says why (`message`, which the engine always gives then)."""
    if check["problem"] or not check["usable"]:
        return {"line_text": check["message"], "line_tone": "problem"}
    return {"line_text": folder_check_line(check["kind"]), "line_tone": FOLDER_LINE_TONES[check["kind"]]}


def music_confirm(check: Mapping, open_path: str | None) -> dict:
    """`needs_yes` and `confirm` of a `FolderCheck`: setting a usable folder needs a yes when it holds other files, or when
    this process has another music folder open (`open_path`; the set then closes the window). One question for both: the
    closing one, led by the other-files sentence when both hold. An unusable folder asks nothing."""
    usable = bool(check["usable"]) and not check["problem"]
    other = usable and check["kind"] == "other_files"
    if usable and closes_window(check["path"], open_path):
        confirm = {"title": CLOSE_TITLE, "body": music_close_body(other), "confirm_label": CLOSE_LABEL, "tone": "primary"}
    elif other:
        confirm = {"title": OTHER_FILES_TITLE, "body": OTHER_FILES_BODY, "confirm_label": OTHER_FILES_LABEL,
                   "tone": "primary"}
    else:
        confirm = None
    return {"needs_yes": confirm is not None, "confirm": confirm}

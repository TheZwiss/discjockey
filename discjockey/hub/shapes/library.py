"""The shapes of the dashboard, the sidebar, the Library, the Sync page's preview and the job snapshot, the playlists
page, Download limits, the run reports and the spectrum (issue 39, phase 2, E7c), and the results of the jobs that
read the playlists, start a sync, save a limit or scan the library. The meanings are those of
`docs/hub-bridge-contract.md` ("Read, any time").

`ANSWERS` maps a method to the shape of its answer without `ok` (a J method: the shape of its job's result); `RESULTS`
maps a job kind to the shape of its `JobFinished.result`."""
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from .common import (Action, AwayMark, ByQuality, CardTone, Confirm, EmptyKind, ErrorKind, LibraryFilter, LibrarySort, MarkTone,
                     PlaylistService, ProblemKind, ProblemWords, Quality, Result, SettingKey, StatusLine, Tone, TrackRow, WaitMark,
                     Which)
from .kernel import F, alias, shape
from .todo import AutoUpgradeBlock, FileState, TrackLink

Service = alias("Service", Literal["qobuz", "youtube", "soundcloud"], const="SERVICES",
                doc="A download service with a daily limit (Download limits): Qobuz, a YouTube Premium account or a "
                    "SoundCloud Go+ account.")
Browser = alias("Browser", Literal["safari", "chrome", "firefox", "brave", "edge"],
                doc="A browser whose login an account uses.")
FolderState = alias(
    "FolderState", Literal["here", "offline", "folder_missing"],
    doc="Where a folder is now: `here`, `offline` (its drive is not connected) or `folder_missing` (not found: moved, "
        "renamed, deleted); the innermost watched folder that is away decides, for its crates too.")
PreviewGroupKey = alias(
    "PreviewGroupKey", Literal["acquire:new", "acquire:retry", "acquire:redownload", "adopt_bought", "upgrade"],
    doc="A group of the Sync page's preview, in the order the page lists them: Download (new), Try again, Download "
        "again, Add a bought file, Look for a better version.")
LibraryView = alias("LibraryView", Literal["all", "unlisted", "playlist", "folder"],
                    doc="Which view of the Library: All tracks, Not in a playlist, a playlist or a folder.")
LibraryFileState = alias(
    "LibraryFileState", Literal["here", "offline", "folder_missing", "file_missing", "no_file"],
    doc="A row's file as the Library says it: a `FileState`, or `no_file` for a playlist song that has no file yet "
        "(only in a playlist view).")
AnySignalKind = alias(
    "AnySignalKind",
    Literal["login_failed", "search_failed", "download_rejected", "preview_only", "duration_mismatch", "auto_stop",
            "cookies_unreadable", "bot_check", "rate_limited", "refused", "premium_missing"],
    doc="A kind of warning sign of any service: Qobuz's six, or a YouTube or SoundCloud account's (SoundCloud has no "
        "`bot_check`).")


# --- the read status, the plan's counts and the estimate ---

@shape
class ReadStatusService(TypedDict):
    """One playlist service the switched-on lines of playlists.txt use."""
    service: Annotated[PlaylistService, F("The service.")]
    name: Annotated[str, F("Its name for the page (Spotify, Qobuz, SoundCloud, YouTube Music).")]
    connected: Annotated[bool, F("Whether its login files exist.")]


@shape
class LoginBlock(ProblemWords):
    """The playlist service that has to be connected, or connected again, before a read, and the banner's words and link
    for it."""
    kind: Annotated[Literal["not_set_up", "login_expired"], F("Why: it was never connected, or its login has run out.")]
    service: Annotated[PlaylistService, F("The service.")]


@shape
class ReadStatus(TypedDict):
    """"Playlists read 2 min ago": how the last playlists read went (the wire field is `read_status`)."""
    read_at: Annotated[str | None, F("When the playlists were last read, an ISO time; null when none was.")]
    minutes_ago: Annotated[int | None, F("Whole minutes since `read_at`; null when none was read.", shown=False)]
    problem: Annotated[ProblemKind | None, F("The last read's problem kind (`offline`: the data shown is older); null "
                                             "when it went well.")]
    message: Annotated[str, F("The problem in words; empty when there is none.")]
    said: Annotated[ProblemWords | None, F("The last read's problem as a page says it; null when `problem` is.")]
    problem_service: Annotated[PlaylistService | None, F("The playlist service `problem` is about; null when no "
                                                         "service's problem. A good read clears it, and so does a "
                                                         "login made for that service (a good Setup or Settings "
                                                         "login, or a good Check again): the page never waits for "
                                                         "a restart.")]
    services: Annotated[list[ReadStatusService], F("The services the switched-on lines of playlists.txt use, in line "
                                                   "order.")]
    login_block: Annotated[LoginBlock | None, F("A playlist service that has to be connected (or connected again) "
                                                "before a read; null when none.")]
    login_block_text: Annotated[str | None, F("Which playlists wait for that login, in one sentence; null without a "
                                              "`login_block`.")]
    blocked: Annotated[bool, F("Whether Read playlists can't run.")]
    blocked_text: Annotated[str | None, F("Why Read playlists can't run: a service to connect first, else setup to "
                                          "finish; null when it can. A running sync is no part of it.")]
    lines_changed: Annotated[bool, F("playlists.txt changed since this read: the plan below is from the old lines.")]
    reading: Annotated[bool, F("A read is running now.")]
    offline: Annotated[bool, F("The last read found no network (`problem` is `offline`).")]
    auto_read: Annotated[bool, F("The hub's one automatic read of this session has started (kept in Python, so also "
                                 "after a window reload).")]


@shape
class Budget(TypedDict):
    """One service's daily allowance today."""
    used: Annotated[int, F("Downloads that counted today.")]
    allowance: Annotated[int, F("What may be downloaded today: the limit, the carried-over days and the extra.")]
    limit: Annotated[int, F("The daily limit setting.")]
    carry_over: Annotated[int, F("What earlier days left unused.")]
    extra: Annotated[int, F("The one-time extra for today.")]
    remaining: Annotated[int, F("What is left of the allowance today.")]


@shape
class RunCounts(TypedDict):
    """What a run did. `added`, `upgraded`, `needs_you`, `not_found` and `moved` count songs, each once however many
    rows it has in the run; a row that names no song (a playlist that could not be read) is in none of them. A song can
    be in two of them: added, and then its check failed in the same run. `lossless`, `lossy` and `problems` count
    rows."""
    lossless: Annotated[int, F("Lossless files it got, new and better versions alike.")]
    lossy: Annotated[int, F("Lossy files it got, new and better versions alike.")]
    problems: Annotated[int, F("Rows that need the user, with those that name no song.")]
    moved: Annotated[int, F("Songs it moved; only a run of an earlier version has any.")]
    added: Annotated[int, F("Songs that got a new file in the library.")]
    by_quality: Annotated[ByQuality | None, F(
        "The added songs by the quality of their file, adding up to `added`; null when none was added, and when the "
        "report did not store the quality of one.")]
    upgraded: Annotated[int, F("Songs that got a better version.")]
    needs_you: Annotated[int, F("Songs that something stands in the way of: those the end of the run lists.")]
    not_found: Annotated[int, F("Those of `needs_you` that no source had.")]


@shape
class RunAutoUpgrade(AutoUpgradeBlock):
    """A run's Auto-upgrade block with its one-line account."""
    line: Annotated[str | None, F("The block's one line (\"Upgraded 2 tracks; your cues stayed. 1 waits for rekordbox "
                                  "to be closed.\"); null when nothing happened.")]


@shape
class RunEnd(TypedDict):
    """How a run ended, as its page and its line say it."""
    state: Annotated[Literal["finished", "nothing", "problems", "stopped", "crashed"], F(
        "The first that fits: \"crashed\" (an unexpected error stopped it), \"stopped\" (by the user), \"problems\" "
        "(something failed), \"nothing\" (it went well and found nothing to do) and \"finished\".")]
    title_text: Annotated[str, F("The headline: \"Sync finished\", \"Sync finished with some problems\", \"Sync "
                                 "stopped\", \"Sync didn't finish\"; \"Auto-upgrade\" for \"Sync\" when the run was "
                                 "that phase alone.")]
    note_text: Annotated[str | None, F("What the headline leaves open: what a stopped run had done and what waits, or "
                                       "\"Nothing changed.\"; null for the other ends.")]


@shape
class RunSummary(TypedDict):
    """One run of the sync as the history lists it (`reports/<run_id>.json`)."""
    run_id: Annotated[str, F("The run's id, the report's stamp.", shown=False)]
    id: Annotated[str, F("The typed id the command line takes, `report:<run_id>` (the window ignores it).",
                         shown=False)]
    started: Annotated[str, F("When the run started, an ISO time.")]
    finished: Annotated[str | None, F("When it finished; null while it never did.")]
    when_text: Annotated[str | None, F("`started` in few words: \"Today 21:47\", \"Yesterday 21:47\", else "
                                       "\"Mon 13 Oct\" (with the year when it is not this one); null for a report "
                                       "without a start.")]
    duration_s: Annotated[int | None, F("How long it ran, in seconds; null when start or finish is not known, and "
                                        "when the finish is before the start (a clock set back).")]
    took_text: Annotated[str | None, F("`duration_s` in few words: \"24 min\", \"1 h 5 min\", \"under a minute\"; "
                                       "null with it.")]
    exit_code: Annotated[int, F("How it ended: 0 well, 1 some failed, 130 stopped.")]
    end: Annotated[RunEnd, F("How it ended, in words.")]
    counts: Annotated[RunCounts, F("What it did.")]
    stopped_after: Annotated[int | None, F("For a stopped run: how many different songs it had done before the "
                                           "stop, not those still waiting or only found by reading the playlists; null "
                                           "otherwise.")]
    kind: Annotated[Literal["sync", "auto_upgrade_only"], F(
        "What the run was: a whole sync, or only its Auto-upgrade phase (`sync run --auto-upgrade-only`, the command "
        "line's; a run from before it is a sync); the window never starts the second.")]
    auto_upgrade: Annotated[RunAutoUpgrade | None, F(
        "The run's Auto-upgrade phase and its one-line account; null when the switch was off for the run.")]


@shape
class EndRow(Result):
    """A song's row as the end of a run shows it. The rows of `lists` carry the two fields below, those of `rest`,
    which are only counted, neither."""
    detail_text: NotRequired[Annotated[str | None, F(
        "The line under the song's name; `note` is the whole sentence. Under \"Needs you\" the folder; how an upgraded "
        "song went; what a waiting or refused one waits for or met; for the other changes what became of the song; "
        "else the note. Null when there is nothing to say.")]]
    act_text: NotRequired[Annotated[Literal["Fix", "Review"] | None, F(
        "The button that opens the song in To-do: Fix under \"Needs you\" and \"Couldn't go in\", Review under "
        "\"Still waiting\", \"Check in rekordbox\" and for a ready upgrade. Null where there is nothing to do, and "
        "when To-do doesn't list the song now.")]]


@shape
class EndPart(TypedDict):
    """One block of songs the end of a run shows (a playlist folder, "Upgraded", "Needs you"), or the rows of a section
    it only counts."""
    key: Annotated[str, F("The part's steady name: the list's `key`; `upgraded`, `waiting` or `refused` in "
                          "`auto_upgrade`; a section's key in `rest`; the folder in `added`.", shown=False)]
    title_text: Annotated[str, F("The heading: \"Needs you\", the playlist folder, \"Upgraded\", \"Still waiting\", "
                                 "\"Couldn't go in\", \"Other changes\", \"Check in rekordbox\", the report's "
                                 "section title.")]
    count_text: Annotated[str, F("How many: \"3 new tracks\" in `added`, else the number.")]
    path: Annotated[str | None, F("The folder Show in Finder opens, a path inside the music folder (`added` only); null "
                                  "where there is none.")]
    rows: Annotated[list[EndRow], F("The rows. Those of `lists` carry `cover_url`, `badge`, `detail_text` and "
                                    "`act_text`, those of `rest` none of them.")]


@shape
class EndList(TypedDict):
    """One list of the end screen of a run."""
    key: Annotated[Literal["needs_you", "added", "auto_upgrade", "placed", "other", "rekordbox"],
                   F("Which list: what needs the user, the new files, the Auto-upgrade, the missing songs whose better "
                     "version went in, the other changes and the rekordbox checks.", shown=False)]
    parts: Annotated[list[EndPart], F("Its parts, none empty: one; one per playlist folder for `added`, up to three "
                                      "(Upgraded, Still waiting, Couldn't go in) for `auto_upgrade`.")]


@shape
class RunDetailForRekordbox(TypedDict):
    """What a run changed for rekordbox."""
    new_files: Annotated[int, F("New files the run put in the library.")]
    folders: Annotated[list[str], F("The folders they are in.")]


@shape
class RunPartLabels(TypedDict):
    """The titles of the Auto-upgrade parts that hold rows of more than one section (`report.PART_LABELS`)."""
    upgraded: Annotated[str, F("The title of the upgraded part.")]
    waiting: Annotated[str, F("The title of the waiting part.")]
    refused: Annotated[str, F("The title of the refused part.")]


@shape
class EndNote(TypedDict):
    """Something the end of a run says in a line of its own, which its numbers can't."""
    key: Annotated[Literal["auto_upgrade", "trouble", "unread", "upgrades", "paused", "limit", "new_since", "checked",
                           "waiting"], F(
        "What the line is about: the Auto-upgrade's own account; an error that names no song; a playlist left unread; "
        "upgrades ready in To-do; songs waiting for a service paused after failed requests, or over its daily limit; "
        "songs new since the preview; songs checked for a better version; the other songs that wait. `trouble`, "
        "`unread`, `paused` and `limit` can stand more than once.", shown=False)]
    text: Annotated[str, F("The line.")]
    act_text: Annotated[Literal["Review"] | None, F(
        "The button that opens To-do's ready upgrades (`upgrades` only); null for the other notes.")]


@shape
class RunDetail(RunSummary):
    """The end screen of a run: its summary, the lists it shows (`lists`) and the rows it only counts (`rest`), which
    together hold every row of the report once, what changed for rekordbox and the upgrades waiting. Every row with a
    `track_id` except those of `queued` and `rest` carries `cover_url`."""
    lists: Annotated[list[EndList], F("The lists the end screen shows, in its order; one with no song is left out.")]
    rest: Annotated[list[EndPart], F("The rows it only counts, one part a section: `checked`, `queued`, `skipped`, "
                                     "`recovered`, and the rows that name no song. No covers, no badges.")]
    notes: Annotated[list[EndNote], F(
        "What the numbers can't say, in the screen's order; each song is counted in one note. The upgrades ready and "
        "the songs new since the preview are told only by the newest report.")]
    sections: Annotated[dict[str, list[Result]], F("The report's rows by section (`report.SECTIONS`).")]
    needs_you: Annotated[list[Result], F("The rows that need the user.")]
    for_rekordbox: Annotated[RunDetailForRekordbox, F("What changed for rekordbox.")]
    upgrades_ready: Annotated[int, F("Upgrades waiting now.")]
    report_md: Annotated[str, F("The report's file, relative to the support folder.", shown=False)]
    said: Annotated[ProblemWords | None, F(
        "A crashed run's problem as a card says it, the words its job's end said; null for every other run.")]
    sync_rest: Annotated[bool, F(
        "True when the run was stopped, songs it left wait for the next sync and no sync has run since: the window then "
        "offers to sync the rest. Songs left out by the user or over a service's daily limit don't count.")]
    queued: Annotated[int, F("How many rows of tracks the run left for later (stopped before, left out, over the limit).")]
    folder_order: Annotated[list[str], F("The playlist folders in playlists.txt order, for grouping the rows.")]
    section_labels: Annotated[dict[str, str], F(
        "The report's own title of every section (`report.SECTIONS`; the end part of the placements reads "
        "`placed_missing`): the window prints them as they are.")]
    part_labels: Annotated[RunPartLabels, F("The titles of the Auto-upgrade parts: the window prints them as they "
                                            "are.")]


@shape
class PlanCounts(TypedDict):
    """What the plan holds, by kind."""
    new: Annotated[int, F("New downloads.")]
    retries: Annotated[int, F("Songs tried again.")]
    redownloads: Annotated[int, F("Songs downloaded again because their file is missing.")]
    bought: Annotated[int, F("Bought files to add.")]
    weekly_checks: Annotated[int, F("Weekly checks for a better version.")]


@shape
class EstimateAccount(TypedDict):
    """Which service the downloads are expected to use: one entry per set-up service, in quality order."""
    service: Annotated[Service, F("The service.")]
    name: Annotated[str, F("Its name for the page.")]
    uses: Annotated[int | None, F("How many downloads it is expected to do; null for an account behind Qobuz, which "
                                  "only gets the tracks Qobuz lacks.")]
    left: Annotated[int, F("What is left of its allowance today.")]
    limit: Annotated[int, F("Its daily limit.")]
    about: Annotated[bool, F("True for every service but Qobuz: an estimate.")]


@shape
class EstimateBase(TypedDict):
    """The plan's estimate without its accounts. `duration_min` counts only the downloads that fit today (the rest
    wait for the next sync at once)."""
    duration_min: Annotated[int, F("How long the downloads that fit today take, in minutes (70 s a download, rounded "
                                   "to 5 minutes).")]
    qobuz_limit: Annotated[int, F("The daily limit setting of Qobuz (kept for one release).", shown=False)]
    qobuz_needed: Annotated[int, F("The downloads the plan needs from Qobuz (kept for one release).", shown=False)]
    qobuz_left: Annotated[int, F("What is left of Qobuz's allowance today (kept for one release).", shown=False)]
    qobuz_uses: Annotated[int, F("The downloads expected from Qobuz today (kept for one release).", shown=False)]
    left: Annotated[int | None, F("Today's remaining allowance; null: no daily limit (only free sources are set "
                                  "up).")]
    limit: Annotated[int, F("The daily limit.")]


@shape
class Estimate(EstimateBase):
    """The estimate of the dashboard's ready plan."""
    accounts: Annotated[list[EstimateAccount], F("The expected split between the services.")]


@shape
class SyncAccount(EstimateAccount):
    """One service of the Sync page's estimate."""
    uses_by_downloads: Annotated[list[int] | None, F(
        "Its `uses` for `n` downloads, `n` = 0 … `qobuz_uses` (the engine's `views.split`); null for a backup behind "
        "Qobuz. The page looks its ticked count up (a larger count takes the last entry) and never repeats the "
        "split.")]


@shape
class SyncEstimate(EstimateBase):
    """The Sync page's estimate: the formula and the split live in the engine, the page looks its subset's count up."""
    accounts: Annotated[list[SyncAccount], F("The expected split between the services.")]
    minutes_by_downloads: Annotated[list[int], F("The minutes for `n` downloads, `n` = 0 … `qobuz_uses` (the most "
                                                 "any ticked subset can run today).")]


# --- the dashboard ---

@shape
class DaySegment(TypedDict):
    """One part of the day bar."""
    count: Annotated[int, F("The tracks it stands for, never 0; the bar draws its share by it.")]
    text: Annotated[str, F("Its words: \"Used 37\", \"Today 23\" (\"This sync 23\" on a bar of the whole day), "
                           "\"Tomorrow 12\", \"Later 215 · ~4 days\", \"28 left\".")]


@shape
class DayBar(TypedDict):
    """What a run takes of the daily download limit, part by part in the order the bar draws them."""
    used: Annotated[DaySegment | None, F("What earlier runs used today, on a bar of the whole day; null without it.")]
    today: Annotated[DaySegment | None, F("What downloads in this run; null when nothing does.")]
    later: Annotated[DaySegment | None, F("What is left for the days after; null when nothing is, or without a daily "
                                          "limit.")]
    free: Annotated[DaySegment | None, F("What is still left of today's limit after this run, on a bar of the whole "
                                         "day with nothing left for later; else null.")]
    text: Annotated[str, F("The whole bar in words, \"Today 23 · Tomorrow 12\"; for one with no part, why: "
                           "\"Everything switched off\", \"Nothing ticked\", \"No downloads\".")]
    note_text: Annotated[str | None, F("\"No daily limit\" without one, else null.")]


@shape
class DashboardLossless(TypedDict):
    """The lossless tile."""
    share: Annotated[float | None, F("The share of the checked files that are lossless, 0 to 1; null when none is "
                                     "checked.")]
    lossless: Annotated[int, F("Songs that are lossless.")]
    total: Annotated[int, F("The songs whose sound is checked, which the share is of.")]
    by_quality: Annotated[ByQuality, F("The songs by quality class.")]
    share_text: Annotated[str, F("The line under the share: \"lossless · 1 of 3 tracks · 1 not found\", \"lossless · no "
                                 "tracks yet\", \"lossless · none checked yet\".")]
    by_quality_text: Annotated[str | None, F("The quality bar in words, \"9 lossless · 2 weak\"; null for an empty bar.")]


@shape
class StillToLoad(TypedDict):
    """How long the rest of the downloads takes at the daily limit. All three are null before the playlists were read,
    and for an account behind Qobuz (Qobuz decides)."""
    count: Annotated[int | None, F("Downloads still to do.")]
    days: Annotated[int | None, F("Days they take at the allowance.")]
    fits_today: Annotated[bool | None, F("Whether they all fit into today's allowance.")]


@shape
class LimitCard(TypedDict):
    """One service's card on Download limits (always all three, in quality order); a service that is not set up has
    zeros."""
    service: Annotated[Service, F("The service.")]
    name: Annotated[str, F("Its name for the page (Qobuz, YouTube Premium, SoundCloud Go+).")]
    set_up: Annotated[bool, F("Whether the service is set up.")]
    used: Annotated[int, F("Downloads that counted today.")]
    allowance: Annotated[int, F("Today's allowance.")]
    warnings: Annotated[int, F("Warning signs of the last 14 days.")]
    new_warnings: Annotated[int, F("Those after the last \"Got it\".")]
    paused: Annotated[bool, F("Paused by the auto-stop: stored as stopped until the next sync starts. An account also counts an "
                                 "`auto_stop` signal of today.")]
    status: Annotated[StatusLine | None, F("The card's state, a mark and its words: paused today (problem), new "
                                           "warnings (warn), all good (good, with how many were seen); null when the "
                                           "service is not set up.")]


@shape
class DashboardTiles(TypedDict):
    """The dashboard's tiles."""
    lossless: Annotated[DashboardLossless, F("The lossless tile.")]
    qobuz_today: Annotated[Budget, F("Qobuz's allowance today.")]
    still_to_load: Annotated[StillToLoad, F("The downloads still to do.")]
    account_today: Annotated[LimitCard | None, F("The first set-up card of `limits()` (Qobuz first, then YouTube "
                                                 "Premium, then SoundCloud Go+); null when no service is set up.")]


@shape
class DashboardReady(Estimate):
    """The plan that is ready: the estimate fields of the preview (without `minutes_by_downloads`) and the counts."""
    counts: Annotated[PlanCounts, F("What the plan holds.")]
    actions: Annotated[int, F("How many actions the plan has.")]
    # the next sync that starts by itself: `SyncOutlook`'s fields of the choice `sync run` takes without a flag
    run_tracks: Annotated[int, F("The tracks that run today: the sync takes no switched-off collection or kind, and the "
                                 "downloads over today's limit wait.")]
    time_value_text: Annotated[str, F("About how long that takes, the number alone for a card: \"~75\", \"0\" with "
                                      "nothing to run, \"1–2\" with bought files alone.")]
    time_unit_text: Annotated[str, F("The unit of that time (\"min\", \"h\").")]
    limit_reached: Annotated[bool, F("Downloads wait and nothing is left of today's limit: they start tomorrow.")]
    blocked_text: Annotated[str | None, F("Why the next sync has nothing to run: everything switched off, or nothing left "
                                          "to run today; null while it has something to run, and while the library is up to "
                                          "date.")]
    # the day card
    day_bar: Annotated[DayBar | None, F("The whole day: what earlier runs used, what the next sync downloads and what is "
                                        "left or waits; `today` and `later` are those of the choice `sync run` takes "
                                        "without a flag. Without a daily limit it has no `used` and no `free`; null then "
                                        "while the library is up to date.")]
    limits_text: Annotated[str | None, F("Whose limit it is and the whole bar's sum, \"Qobuz · 80 today\", \"Both "
                                         "accounts · 70 today\": the accounts downloads count against, Qobuz alone when "
                                         "it is set up; null without a daily limit.")]
    limits_tip_text: Annotated[str | None, F("Where that sum comes from, a line for each of those accounts: \"Qobuz: 60 "
                                             "+ 20 carried over\"; null with `limits_text`.")]
    up_to_date_text: Annotated[str | None, F("Under \"Up to date\": \"5 playlists · 49 tracks\", as "
                                             "`SyncPreview.up_to_date_text`; null while the plan holds an action.")]


@shape
class DashboardNeedsYou(TypedDict):
    """What waits for the user."""
    upgrades: Annotated[int, F("Better versions waiting.")]
    upgrades_text: Annotated[str | None, F("`upgrades` in words, \"3 upgrades ready\"; null with none.")]
    swappable: Annotated[int, F("Of them, those a swap keeps the cues for.")]
    not_found: Annotated[int, F("Songs nobody has.")]
    weak: Annotated[int, F("Songs of weak quality.")]


@shape
class DashboardFolder(TypedDict):
    """One playlist folder's bar."""
    folder: Annotated[str, F("The playlist's folder name.")]
    tracks: Annotated[int, F("Songs the playlist holds.")]
    lossless_share: Annotated[float | None, F("The share of its checked files that are lossless; null when none is "
                                              "checked.")]
    by_quality: Annotated[ByQuality, F("Its songs by quality class.")]
    by_quality_text: Annotated[str | None, F("Its quality bar in words; null for an empty bar.")]
    count_text: Annotated[str, F("Its number column: \"49 · 82 %\", \"empty\".")]
    tip_text: Annotated[str, F("Its tooltip: \"Hard_Bounce · 49 tracks · 82 % lossless · 1 not found\", "
                               "\"Hard_Bounce · empty\".")]


@shape
class Dashboard(TypedDict):
    """The start page. `ready` is null until the playlists were read; `empty` says why the page has nothing to show."""
    greeting: Annotated[str, F("Good morning, afternoon or evening.")]
    read_status: Annotated[ReadStatus, F("How the last playlists read went.")]
    tiles: Annotated[DashboardTiles, F("The tiles.")]
    ready: Annotated[DashboardReady | None, F("What the next sync would do; null until the playlists were read.")]
    needs_you: Annotated[DashboardNeedsYou, F("What waits for the user.")]
    folders: Annotated[list[DashboardFolder], F("One bar per playlist folder, in playlists.txt order.")]
    folders_text: Annotated[str, F("How many `folders` lists: \"1 playlist\", \"5 playlists\".")]
    last_runs: Annotated[list[RunSummary], F("The newest runs.")]
    has_more_runs: Annotated[bool, F("There are more runs than `last_runs` lists.")]
    next_checks: Annotated[int | None, F("Weekly checks in the preview; null until the playlists were read.")]
    empty: Annotated[EmptyKind | None, F("Why the page has nothing to show, or null.")]


# --- the sidebar ---

@shape
class FolderRef(TypedDict):
    """A folder of the sidebar, by its key and its name."""
    target: Annotated[str, F("The folder's key, `folder:<path>`.", shown=False)]
    name: Annotated[str, F("Its name: a watched folder's own, a crate's `label`.")]


@shape
class Crate(TypedDict):
    """A crate: a folder below a watched import folder that holds music itself (wrapper folders get no row)."""
    path: Annotated[str, F("The folder's path.", shown=False)]
    label: Annotated[str, F("Its short name in the browser (\"Hardtechno › 2019\", \"Bounce · Old Sets\" when another "
                            "crate has the name).")]
    name: Annotated[str, F("The folder's own name.")]
    tip: Annotated[str, F("The whole way from the watched folder (\"Rekordbox Library › Hardtechno › 2019\").")]
    files: Annotated[int, F("The files at or below it.")]
    hidden: Annotated[bool, F("Out of the sidebar: the user's switch, else the default (shown, but hidden under a "
                              "folder with `too_many` crates).")]
    has_crates: Annotated[bool, F("Another crate lies below it.")]
    search_words: Annotated[str, F("The folders between the watched folder and the crate, parted by blanks: more words "
                                   "to find it by (an album by its artist's folder).", shown=False)]


@shape
class SidebarCrate(Crate):
    """A crate as the sidebar lists it."""
    target: Annotated[str, F("The collection's key, `playlist:<ref>` or `folder:<path>`: what `edit_favourites` and "
                              "`set_sync_scope` take.", shown=False)]
    tip_text: Annotated[str, F("The row's tooltip, its lines parted by a line break.")]
    state_text: Annotated[str | None, F("Why the folder isn't there (\"Offline: connect the drive\"); null when it "
                                        "is.")]
    favourite: Annotated[bool, F("It is one of the Favourites.")]
    reveal_path: Annotated[str | None, F("What `reveal` opens in Finder: the crate's path; null while its watched folder is away.", shown=False)]
    around: Annotated[list[FolderRef], F("The folders it lies in, outer to inner: its watched folder, then the shown "
                                         "crates that hold it.", shown=False)]


@shape
class WatchedEntry(TypedDict):
    """A watched import folder in the sidebar, by name."""
    path: Annotated[str, F("The folder as the snapshot spells it.", shown=False)]
    name: Annotated[str, F("The folder's name.")]
    place: Annotated[str, F("Its path in words (\"~/Music/Old\", \"Example Drive › Music\").")]
    files: Annotated[int, F("The imported files at or below it, leaving out those an import still has to work "
                            "through.")]
    state: Annotated[FolderState, F("Where the folder is now, checked live.")]
    too_many: Annotated[bool, F("It has more than 25 crates: the folder is then one row.")]
    crate_count: Annotated[int, F("How many crates it has.")]
    crates: Annotated[list[SidebarCrate], F("All its crates in label order, hidden ones too.")]
    target: Annotated[str, F("The collection's key, `playlist:<ref>` or `folder:<path>`: what `edit_favourites` and "
                              "`set_sync_scope` take.", shown=False)]
    tip_text: Annotated[str, F("The row's tooltip, its lines parted by a line break.")]
    state_text: Annotated[str | None, F("Why the folder isn't there (\"Offline: connect the drive\"); null when it "
                                        "is.")]
    favourite: Annotated[bool, F("It is one of the Favourites.")]
    reveal_path: Annotated[str | None, F("What `reveal` opens in Finder: the folder's path; null while it is away.", shown=False)]


@shape
class Favourite(TypedDict):
    """A Favourite, resolved. Keys whose playlist or folder is gone are left out of the answer (the engine keeps them
    stored, and an edit leaves them their places)."""
    key: Annotated[str, F("`playlist:<ref>` or `folder:<path>`: what `edit_favourites` takes.", shown=False)]
    kind: Annotated[Literal["playlist", "folder"], F("A playlist or a folder.")]
    name: Annotated[str, F("The playlist's folder name, or a crate's `label`.")]
    service: Annotated[PlaylistService | None, F("A playlist's service; null for a folder.")]
    enabled: Annotated[bool, F("A playlist's switch; true for a folder.")]
    count: Annotated[int | None, F("A playlist's songs (null: never read) or a folder's files.")]
    path: Annotated[str | None, F("The folder's path; null for a playlist.", shown=False)]
    state: Annotated[FolderState, F("A playlist is `here`; a crate has its watched folder's.")]
    tip_text: Annotated[str, F("The row's tooltip, its lines parted by a line break: its row's, but a hidden crate's "
                               "leaves out that it is hidden.")]
    state_text: Annotated[str | None, F("Why the folder isn't there (\"Offline: connect the drive\"); null when it "
                                        "is.")]
    dim: Annotated[bool, F("A playlist that is switched off is dimmed; a folder never is.")]
    dim_text: Annotated[str | None, F("Why the row is dimmed (\"switched off\"); null when it isn't.")]
    hidden: Annotated[bool, F("A crate that is hidden from the sidebar: it has no Sync switch of its own and goes with "
                              "its folder. False for everything else.", shown=False)]
    reveal_path: Annotated[str | None, F("What `reveal` opens in Finder: a playlist's and a Library folder's place in the music folder, an import folder's or crate's path; null while there is nothing to show (the folder is away, or a playlist has none yet).", shown=False)]
    around: Annotated[list[FolderRef], F("The folders it lies in, outer to inner: its watched folder, then the shown "
                                         "crates that hold it. Empty for all but a crate.", shown=False)]


@shape
class SidebarPlaylist(TypedDict):
    """One line of playlists.txt in the sidebar."""
    name: Annotated[str, F("The playlist's folder name.")]
    ref: Annotated[str, F("The playlist's token: a Spotify id stays bare, any other service is `service:id`.",
                          shown=False)]
    service: Annotated[PlaylistService | None, F("Its service.")]
    enabled: Annotated[bool, F("Whether the line is switched on.")]
    songs: Annotated[int | None, F("The distinct songs of its read record; null: never read. A read that found no "
                                   "song is 0.")]
    target: Annotated[str, F("The collection's key, `playlist:<ref>` or `folder:<path>`: what `edit_favourites` and "
                              "`set_sync_scope` take.", shown=False)]
    tip_text: Annotated[str, F("The row's tooltip, its lines parted by a line break.")]
    dim: Annotated[bool, F("The playlist is switched off: its row is dimmed.")]
    dim_text: Annotated[str | None, F("Why the row is dimmed (\"switched off\"); null when it isn't.")]
    favourite: Annotated[bool, F("It is one of the Favourites.")]
    reveal_path: Annotated[str | None, F("What `reveal` opens in Finder: its folder in the music folder (`Library/<name>`); null until it has one.", shown=False)]


@shape
class SidebarLibraryFolder(TypedDict):
    """A `Library/` folder with files that no playlist line uses."""
    path: Annotated[str, F("`Library/<name>`, what `library(\"folder\", …)` takes.", shown=False)]
    name: Annotated[str, F("The folder's name.")]
    files: Annotated[int, F("The files at or below it.")]
    target: Annotated[str, F("The collection's key, `playlist:<ref>` or `folder:<path>`: what `edit_favourites` and "
                              "`set_sync_scope` take.", shown=False)]
    tip_text: Annotated[str, F("The row's tooltip, its lines parted by a line break.")]
    favourite: Annotated[bool, F("It is one of the Favourites.")]
    reveal_path: Annotated[str | None, F("What `reveal` opens in Finder: `path`.", shown=False)]


@shape
class CollectionSwitch(TypedDict):
    """The Sync switch of one playlist or folder and what its tooltip says."""
    on: Annotated[bool, F("It is in the sync.")]
    can: Annotated[bool, F("It can be switched (never for a playlist switched off on the Playlists page unless the "
                           "stored read was made while it was on, a crate under a folder that is off, or a crate hidden "
                           "from the sidebar).")]
    dim: Annotated[bool, F("Its row is drawn as switched off: a playlist switched off on the Playlists page of which "
                           "the sync plan holds nothing (never a folder or a crate; a read made while it was on keeps "
                           "it bright). Away from the Sync page the row's own `dim` stands.")]
    dim_text: Annotated[str | None, F("\"switched off\", what a dimmed row says; null without `dim`.")]
    tip_text: Annotated[str, F("Its tooltip.")]
    empty_tip_text: Annotated[str | None, F("The tooltip when a plan holds nothing of it; null while it is off, and "
                                            "where `tip_text` holds whatever the plan says.")]
    locked_tip_text: Annotated[str | None, F("The tooltip while a sync runs; null where `tip_text` holds then too (a "
                                             "playlist switched off on the Playlists page, a hidden crate).")]


@shape
class Sidebar(TypedDict):
    """Counts and lists for the sidebar. Every `files` count is the length of the `rows` of the view it opens, as are
    `all_tracks`, `not_in_playlist` and a playlist's `songs`."""
    todo: Annotated[int, F("The to-do badge.")]
    todo_text: Annotated[str | None, F("To-do's signal in words, \"5 to look at\" (words.todo_signal); null when `todo` "
                                       "is 0.")]
    all_tracks: Annotated[int, F("All tracks.")]
    not_in_playlist: Annotated[int, F("Songs in no playlist.")]
    limits_warning: Annotated[bool, F("A set-up service has a warning sign the user has not marked as seen (\"Got "
                                      "it\"), or is paused today: the dot on Download limits.")]
    limits_warning_text: Annotated[str | None, F("That dot in words (words.limits_signal); null without "
                                                 "`limits_warning`.")]
    favourites: Annotated[list[Favourite], F("The Favourites in their stored order.")]
    playlists: Annotated[list[SidebarPlaylist], F("Every line of playlists.txt in file order, switched-off ones "
                                                  "too.")]
    watched: Annotated[list[WatchedEntry], F("The watched import folders (not the Library) by name.")]
    library_folders: Annotated[list[SidebarLibraryFolder], F("The Library folders with files that no playlist line "
                                                             "uses, by name (case and accents ignored).")]
    switches: Annotated[dict[str, CollectionSwitch], F(
        "The Sync switch of every playlist line, watched folder, crate and Library folder above, by target; `sync scope "
        "show` says what is off.", shown=False)]


@shape
class CrateSaved(TypedDict):
    """What `set_crate_shown` answers: a brief save that starts no job."""
    path: Annotated[str, F("The crate's path.", shown=False)]
    shown: Annotated[bool | None, F("The state asked for: shown (true), hidden (false), or the folder's default (null). "
                                    "Only a state that differs from the default is stored.")]


@shape
class CratesSaved(TypedDict):
    """What `set_crates_shown` answers: a brief save that starts no job."""
    paths: Annotated[list[str], F("The crates' paths (a path given twice counts once).", shown=False)]
    shown: Annotated[bool | None, F("The state asked for: shown (true), hidden (false), or the folder's default (null). "
                                    "Only a state that differs from the default is stored.")]


# --- the Sync page's preview and the job snapshot ---

SyncKind = alias(
    "SyncKind", Literal["new", "retry", "redownload", "bought", "weekly"],
    doc="Why a row is in the Sync plan: a new song to download, one not found last time, one to download again, a "
        "bought file to add, a weekly check for a better version.")

PreviewAction = TypedDict("PreviewAction", {
    "id": Annotated[str, F("The action's id in this plan (`act:<kind>:<track>:<n>`); sent back ticked to `start_sync`.",
                           shown=False)],
    "kind": Annotated[str, F("What the action does (acquire, adopt_bought, upgrade).")],
    "reason": Annotated[str | None, F("Why: new, retry or redownload for a download; null for the others.")],
    "why": Annotated[SyncKind, F("Why the row is in the plan, one word per kind of row (on `never` rows too).")],
    "track_id": Annotated[str, F("The song's id.", shown=False)],
    "artist": Annotated[str, F("The artist.")],
    "title": Annotated[str, F("The title.")],
    "folder": Annotated[str, F("The playlist folder it goes to.")],
    "to_dir": Annotated[str, F("The folder it lands in (`Library/<folder>`).")],
    "to_not_lossless": Annotated[bool, F("It would land in the folder's `not_lossless` folder.")],
    "src": Annotated[str | None, F("The file it starts from; null when none.", shown=False)],
    "cover_url": Annotated[str | None, F("The cover's media URL, else the Spotify image URL, else null.",
                                         shown=False)],
    "in": Annotated[list[str], F(
        "The collections of the browser column the song belongs to (issue 37), by their targets: every playlist "
        "whose read holds it (`playlist:<ref>`, playlists.txt order), then the folders its file sits in, outer to "
        "inner (`folder:<path>`). Sync leaves the row out only when every one of them is switched off; empty: nothing "
        "can switch it off.", shown=False)],
    "run": NotRequired[Annotated[int, F("The order the sync works through the actions (kind, then playlist order); "
                                        "not on `never` rows.")]],
    "section": NotRequired[Annotated[str, F(
        "The section it stands under: its `folder` while that collection is switched on, else the first playlist it is "
        "in that is on, else its innermost folder that is on; its `folder` when nothing it is in is on. Not on `never` "
        "rows.")]],
    "left_out": NotRequired[Annotated[bool, F(
        "The Sync switches leave it out: every collection it is in is off, or its weekly kind is. Not on `never` "
        "rows.")]],
})
shape(PreviewAction)


@shape
class PlanKind(TypedDict):
    """One kind of row of the Sync plan, with its words and how many it has."""
    key: Annotated[SyncKind, F("The kind.", shown=False)]
    label: Annotated[str, F("Its name (\"New downloads\", \"Lossy files\").")]
    tip_text: Annotated[str, F("What the kind means.")]
    why_text: Annotated[str, F("Why a row of it is in the plan, for the row's tooltip and its why column.")]
    count: Annotated[int, F("Its rows in collections that are switched on (a switched-off kind's included).")]
    off: Annotated[bool, F("The kind is switched off (only `retry` and `weekly` can be).")]
    can_never: Annotated[bool, F("Its songs can be set to \"never download\" (they have no file yet).")]


@shape
class ServiceUse(TypedDict):
    """What a run uses of one account with a daily limit."""
    service: Annotated[Service, F("The service.", shown=False)]
    name: Annotated[str, F("Its short name (\"YouTube\").")]
    text: Annotated[str, F("The sentence, with the account's full name (\"Qobuz today: uses 10 of 10 left\").")]
    short_text: Annotated[str, F("The numbers alone: \"10 of 10\", \"~4 of 30\" for an estimate, \"30 left\" for a "
                                 "backup behind Qobuz.")]
    share: Annotated[float | None, F("The share of what is left today that the run uses, 0 to 1 (1 with nothing left); "
                                     "null for a backup behind Qobuz, which has no share.")]


@shape
class OutlookSection(TypedDict):
    """The head of one section of the plan's rows, with these ticks."""
    name: Annotated[str, F("Its name, as `SyncPreview.sections` says it.")]
    total: Annotated[int, F("Its rows the sync would take.")]
    ticked: Annotated[int, F("The ticked ones among them.")]
    text: Annotated[str, F("The count as a sentence: \"3 of 5 ticked · 1 next sync\".")]
    all_wait: Annotated[bool, F("Every ticked download of it waits for the next sync: the head says it, the rows "
                                "don't.")]
    all_ticked: Annotated[bool, F("Every row of it the sync would take is ticked.", shown=False)]
    none_ticked: Annotated[bool, F("No row of it the sync would take is ticked.", shown=False)]


@shape
class SyncOutlook(TypedDict):
    """What the ticked actions of a Sync plan mean before Start."""
    run_tracks: Annotated[int, F("The tracks that run today: the ticked ones in the Sync scope, without the downloads "
                                 "that wait.")]
    time_value_text: Annotated[str, F("About how long that takes, the number alone for a card: \"~75\", \"~2.5\", \"0\" "
                                      "with nothing to run, \"1–2\" with bought files alone.")]
    time_unit_text: Annotated[str, F("The unit of that time (\"min\", \"h\").")]
    today: Annotated[int, F("The downloads that run today.")]
    later: Annotated[int | None, F("The downloads in the Sync scope that are left after this run, ticked or not; null "
                                   "without a daily limit.")]
    later_days: Annotated[int | None, F("The days those take at the daily limit; null when no limit gives a number (none "
                                        "is set, or it is 0).")]
    limit_reached: Annotated[bool, F("Downloads are ticked and nothing is left of today's limit: they start "
                                     "tomorrow.")]
    day_bar: Annotated[DayBar, F("The bar of today against the days after.")]
    waiting_text: Annotated[str | None, F("The ticked downloads over today's limit (\"12 ticked wait for the next "
                                          "sync\"); null when none waits, when nothing is left today, and when the "
                                          "bar's later part is that number already.")]
    next_sync: Annotated[list[str], F("The ids of the ticked downloads over today's allowance, in the order the sync "
                                      "works: they wait for the next sync.", shown=False)]
    services: Annotated[list[ServiceUse], F(
        "What the ticked downloads use of each account with a daily limit, in quality order; empty without a ticked "
        "download. While nothing is left to download today, an account with nothing left is not in it.")]
    sections: Annotated[list[OutlookSection], F("The head of each of `SyncPreview.sections`, in its order.")]
    blocked: Annotated[bool, F("These ticks leave Start nothing to run.")]
    blocked_text: Annotated[str | None, F("Why: everything switched off, nothing ticked, or nothing left to run today; "
                                          "null while something runs. Never about a running job.")]
    start_text: Annotated[str, F("Start's words: \"Start sync · 66 tracks\", or \"Start sync\" when nothing runs "
                                 "today.")]


@shape
class SyncPreset(TypedDict):
    """One of the "how many" choices of a plan."""
    key: Annotated[Literal["5", "10", "25", "50", "fits", "all"], F("The choice.", shown=False)]
    label: Annotated[str, F("Its words (\"10\", \"7 · fits today\", \"All 12\").")]
    chip_text: Annotated[str, F("Its words on a chip: \"10\", \"7 ✦\" for what fits today, \"All 12\".", shown=False)]
    downloads: Annotated[int, F("How many downloads it ticks.")]
    stands_for: Annotated[list[str], F("The choices a person may have kept that mean this one now, its own first (25 with "
                                       "8 downloads is \"All 8\"). A choice stands under one choice or under none: \"fits\" "
                                       "with nothing left today under none.", shown=False)]
    selected: Annotated[list[str], F("The ids of the actions it ticks: every action in the Sync scope that is no download "
                                     "and the first downloads in scope, in the order the sync works.", shown=False)]
    outlook: Annotated[SyncOutlook, F("What its ticks mean before a start: `sync_outlook` of `selected`.")]


@shape
class PreviewGroup(TypedDict):
    """One group of the preview's actions."""
    key: Annotated[PreviewGroupKey, F("The group.", shown=False)]
    label: Annotated[str, F("The group's title (Download (new), Try again, Download again, Add a bought file, Look "
                            "for a better version).")]
    actions: Annotated[list[PreviewAction], F("Its actions.")]


@shape
class PlanSection(TypedDict):
    """One section of the plan's rows: the playlist or folder they stand under."""
    name: Annotated[str, F("Its name, as the rows' `section` says it.")]
    marked: Annotated[bool, F("A row in it has something to say beside its name: it is no plain new song, or it is a "
                              "download that may wait for the next sync while others run today.")]


@shape
class SyncPreviewAmbiguous(TypedDict):
    """A song whose files the sync cannot tell apart."""
    track_id: Annotated[str, F("The song's id.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    folder: Annotated[str, F("The playlist folder.")]
    files: Annotated[list[str], F("The files that could be it.")]


@shape
class SyncPreviewDropped(TypedDict):
    """A song the plan dropped."""
    track_id: Annotated[str, F("The song's id.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    folder: Annotated[str, F("The playlist folder.")]


@shape
class PlaceNotes(TypedDict):
    """The engine's sentence for the placements of parked better versions."""
    closed: Annotated[str, F("The sentence while rekordbox is closed.")]
    open: Annotated[str, F("The sentence while rekordbox is open.")]


@shape
class StartNote(TypedDict):
    """The note under Start for one state of rekordbox."""
    tone: Annotated[Literal["info", "warn"], F("`warn`: rekordbox has to be quit before the sync ends.", shown=False)]
    text: Annotated[str, F("The sentence: the upgrades', or the placements' when no upgrade is named.")]
    place_text: Annotated[str | None, F("The placements' sentence after the upgrades' one; null when `text` says it or "
                                        "nothing is placed.")]


@shape
class StartNotes(TypedDict):
    """The note under Start by whether rekordbox runs; each null when there is nothing to say then."""
    closed: Annotated[StartNote | None, F("While rekordbox is closed.")]
    open: Annotated[StartNote | None, F("While rekordbox is open.")]
    unknown: Annotated[StartNote | None, F("While it can't be told whether rekordbox runs: only what holds either way "
                                           "(the placements).")]


@shape
class SyncPreviewAutoUpgrade(TypedDict):
    """Auto-upgrade before a start. Null in the preview when the switch is off and nothing is to be placed."""
    on: Annotated[bool, F("The Auto-upgrade switch.")]
    ready: Annotated[int, F("The upgrades the sync's last phase would put in place (those that would wait for "
                            "rekordbox included; nothing of rekordbox's library is opened for it).")]
    places: Annotated[int, F("The missing songs it would put their parked better version in (with the switch off "
                             "too).")]
    place_notes: Annotated[PlaceNotes | None, F("The engine's sentence for them (rekordbox closed / open); null with "
                                                "none.")]
    notes: Annotated[StartNotes, F("The note under Start, by whether rekordbox runs.")]
    start_note: Annotated[str | None, F("The note as it holds while the preview is made, as one line; null with nothing "
                                        "to say. The window picks from `notes` by rekordbox's state of the moment.",
                                        shown=False)]


@shape
class SyncPreview(TypedDict):
    """The check before Start. Each action's `id` is sent back ticked to `start_sync`. Before the first read the
    counts are 0, `counts` and `estimate` null and `collections` empty."""
    read_status: Annotated[ReadStatus, F("How the last playlists read went.")]
    counts: Annotated[PlanCounts | None, F("What the plan holds; null before a read.")]
    kinds: Annotated[list[PlanKind], F(
        "The kinds the plan has in any collection, in the strip's order (new, redownload, retry, weekly, bought); a kind "
        "stays listed at 0, so the rows stay put while they are switched. Empty before a read.")]
    weekly_kinds: Annotated[list[PlanKind], F(
        "The two kinds that can be switched off (`retry`, `weekly`), always both after a read, whether the plan has rows "
        "of them or not.", shown=False)]
    scope_tracks: Annotated[int, F("How many tracks the sync would take with these switches; 0 before a read.")]
    scope_text: Annotated[str, F(
        "The line under that number: where they are, or that everything is switched off; empty when nothing is planned.")]
    left_out_text: Annotated[str | None, F(
        "The head of the note on what the switches leave out of the plan: \"4 more tracks left out\", without \"more\" "
        "when the sync takes no row; null when they leave nothing out.")]
    left_out_where_text: Annotated[str | None, F(
        "Which switches do that, as the page has them: playlists and folders on its left, the weekly checks on its right; "
        "null with `left_out_text`.", shown=False)]
    limits_text: Annotated[str | None, F(
        "Under the day bar: what the \"✦\" of a choice means while a preset is `fits`, and the daily limit while there is "
        "one; null with neither.", shown=False)]
    waiting_answers: Annotated[int, F("Songs held back until the user answers \"Is this the same song?\" (not "
                                      "downloaded meanwhile).")]
    waiting_answers_text: Annotated[str | None, F("The sentence for them; null with none.")]
    deferred_checks: Annotated[int, F("First upgrade checks of imported music that the per-run cap left for later "
                                      "runs.")]
    deferred_checks_text: Annotated[str | None, F("The sentence for them; null with none.")]
    auto_read_due: Annotated[bool, F("The Sync page should start this session's automatic read now: none has started, "
                                     "setup is done, and no read and no sync runs.", shown=False)]
    groups: Annotated[list[PreviewGroup], F("The actions by group, in the order the page lists them.")]
    estimate: Annotated[SyncEstimate | None, F("How long it takes and which service does the downloads; null before "
                                               "a read.")]
    never: Annotated[list[PreviewAction], F("Downloads left out because the user said \"never download\" (rows "
                                            "without `run`).")]
    never_text: Annotated[str | None, F("The line of the closed list over `never`; null while it is empty.")]
    folders: Annotated[list[str], F("The playlist folders in playlists.txt order.")]
    in_playlists: Annotated[int | None, F("The unique Spotify tracks read; null before a read.")]
    ambiguous: Annotated[list[SyncPreviewAmbiguous], F("Songs whose files the sync cannot tell apart.")]
    ambiguous_text: Annotated[str | None, F("The line of the closed list over `ambiguous`; null while it is empty.")]
    dropped: Annotated[list[SyncPreviewDropped], F("Songs the plan dropped.")]
    dropped_text: Annotated[str | None, F("The line of the closed list over `dropped`; null while it is empty.")]
    notes: Annotated[list[str], F("Notes of the plan, in words.")]
    notes_text: Annotated[str | None, F("The line of the closed list over `notes`: how many; null while it is empty.")]
    empty: Annotated[EmptyKind | None, F("Why the page has nothing to show, or null.")]
    up_to_date_text: Annotated[str | None, F(
        "Under \"Up to date\": \"5 playlists · 49 tracks\", the read's playlists and tracks; null unless `empty` is "
        "`up_to_date`.")]
    collections: Annotated[dict[str, str], F(
        "Every collection a row is `in`, by its target, to its name as the plan's sections name it (\"Techno\", "
        "\"Techno › 2019\"); empty before the first read.")]
    collections_text: Annotated[dict[str, str], F(
        "The tooltip of each collection with a row whose kind is on, by target: \"Techno · 12 tracks to sync\", a crate "
        "under its own name; empty before the first read.", shown=False)]
    auto_upgrade: Annotated[SyncPreviewAutoUpgrade | None, F(
        "Auto-upgrade before a start; null: the switch is off and nothing is to be placed (or settings.json cannot "
        "be read, or there is no preview).")]
    read_id: Annotated[str | None, F("The stored read the plan is derived from (`read:<n>`); null before the first "
                                     "read.", shown=False)]
    plan_id: Annotated[str | None, F("The id this plan is stored under (`plan:<12 hex>`, 24 h); Start and `sync run "
                                     "--plan` run only its actions. Null before the first read.")]
    presets: Annotated[list[SyncPreset], F("The \"how many\" choices, by downloads; empty when no action is in the "
                                           "Sync scope.")]
    default_how_many: Annotated[str | None, F("The choice to start from (a preset's `key`): `fits` when it is offered, "
                                              "else `all`; null when there are no choices.")]
    search: Annotated[str | None, F("The words the actions of `groups` were narrowed to (the command line's "
                                    "`--search`); null for the whole plan. Everything else is the whole plan's.")]
    sections: Annotated[list[PlanSection], F(
        "The sections that hold a row the sync would take (not left out), in the order the page draws them: "
        "playlists.txt, then the others as the sync reaches them.")]


@shape
class PlannedAction(TypedDict):
    """One planned action of a running job, copied from `RunStarted.actions`."""
    kind: Annotated[str, F("What the action does.")]
    track_id: Annotated[str, F("The song's id.", shown=False)]
    title: Annotated[str, F("The title.")]
    artist: Annotated[str, F("The artist.")]
    image_url: NotRequired[Annotated[str | None, F("The cover.", shown=False)]]


@shape
class JobSnap(TypedDict):
    """A job's snapshot after a window reload (the events are not shapes: `tests/fixtures/hub_events.schema.json` pins
    them)."""
    id: Annotated[str, F("The job's id.", shown=False)]
    kind: Annotated[str, F("The job kind (`sync`, `refresh`, `tidy`, ...).")]
    track_id: Annotated[str | None, F("The song the job works on; null for a job on none.", shown=False)]
    started: Annotated[str, F("When it started, an ISO time.")]
    running: Annotated[bool, F("It is running.")]
    stopping: Annotated[bool, F("A stop was asked and the job ends after its current step.")]
    batch_kind: NotRequired[Annotated[Literal["upgrade", "convert", "mixed"] | None, F(
        "An AIFF batch job's (`upgrade_batch`, `aiff_batch`, `batch_resume`, `upgrade_add_new`, `upgrade_discard`) "
        "batch kind, else null: `upgrade` for Same track, `convert` for what Convert, Give it its clean name, Make "
        "all and the CDJ group's Convert all start; for `batch_resume` the stopped batch's own kind. After a reload it "
        "says whose batch runs; the live `JobStarted` event carries the same.")]]
    last: Annotated[Any, F(
        "The newest event of each type, as events.ts `HubEvent`, by the event's type name, without what a later event "
        "made untrue: `ActionStarted` drops `StepChanged`, `Progress`, `Waiting`, `SourceChosen` and `Checked`; "
        "`SourceChosen` drops `Progress` and `Checked`; `StepChanged` drops `Waiting`, and a `Progress` of another "
        "step.")]
    usage: NotRequired[Annotated[list[Any], F(
        "The newest `AccountUsage` event of each service, in the order the services first reported (`last` keeps only "
        "the newest one overall); empty until one was sent (a sync with Qobuz sends Qobuz's before it downloads).")]]
    results: Annotated[Any, F("The `ActionFinished` events so far, as events.ts `HubEvent`s, in a list.")]
    finished: Annotated[Any, F("The `JobFinished` event as events.ts `HubEvent`, null while the job runs.")]
    actions: Annotated[list[PlannedAction], F("The run's planned actions in the order the run does them; empty until "
                                              "a run started and for jobs without a run.")]


@shape
class SyncArgs(TypedDict):
    """What a sync was started with."""
    plan_id: Annotated[str | None, F("The plan it ran (`plan:<12 hex>`); null when the record has none.")]
    selected: Annotated[list[str], F("The ids of the actions ticked, in the plan.", shown=False)]


@shape
class LastSync(TypedDict):
    """The newest sync of this music folder, from the job registry."""
    job: Annotated[str, F("Its job id.")]
    args: Annotated[SyncArgs, F("What it was started with.")]
    ended: Annotated[str | None, F("When it ended, an ISO time; null while it runs.")]


@shape
class ConsoleHolder(TypedDict):
    """Another process that holds the library lock: what the window's banner says and the job it names (`ConsoleBusy`
    carries the same fields)."""
    job: Annotated[str | None, F("The holder's job id in the registry; null for a holder with no registry entry.",
                                 shown=False)]
    via: Annotated[Literal["terminal", "window"] | None, F(
        "Where the holder runs: the Terminal or another window; null for a holder with no registry entry.")]
    kind: Annotated[str | None, F("The holder's job kind (`sync`, `tidy`, ...); null for a holder with no registry "
                                  "entry.")]
    line: Annotated[str | None, F("Where the holder is: which song a sync has in work, else how many are done, each "
                                  "of how many (\"4 of 60\"), with the item where there is one; null before it says.")]
    text: Annotated[str, F("What the window says while it holds the library: the job, where it runs, how far it is.")]
    sentence_text: Annotated[str, F("`text` as a sentence, for a banner that says more after it.")]
    where: Annotated[str | None, F(
        "Where it runs as the Sync page's live view says it (\"In the Terminal\", \"In another window\"); null for a "
        "holder with no registry entry.")]


@shape
class Blocks(TypedDict):
    """What the jobs that run now keep from starting, in this window or in another process."""
    writes: Annotated[bool, F("A change to the library or the settings can't start.")]
    writes_text: Annotated[str | None, F("Why a change can't start; null while it can.")]
    network_reads: Annotated[bool, F("A search, a preview or a read of the playlists can't start: a sync runs.")]
    network_reads_text: Annotated[str | None, F("Why such a read can't start; null while it can.")]
    accounts: Annotated[bool, F("An account's buttons are off.")]
    accounts_text: Annotated[str | None, F("Why they are off: what keeps a change from starting, else a sign-in that "
                                           "waits for the browser; null while they work.")]
    switches: Annotated[Literal["sync", "change"] | None, F(
        "What holds the collections' Sync switches: `sync`, a sync of this library (the window's or another process's); "
        "`change`, another process's other job; null when they switch.", shown=False)]


@shape
class JobStatus(TypedDict):
    """The snapshot after a window reload."""
    job: Annotated[JobSnap | None, F("The running write job; null when none runs.")]
    refresh_running: Annotated[bool, F("A playlists read is running.")]
    console_running: Annotated[bool, F("A console command is running.")]
    console: Annotated[ConsoleHolder | None, F("Who holds the library lock besides this window, the Terminal's job or "
                                               "another window's; null when nothing does. After a reload the banner "
                                               "names the job from it at once.")]
    read_status: Annotated[ReadStatus, F("How the last playlists read went.")]
    last_sync: Annotated[LastSync | None, F("The newest sync of this music folder, the window's or the terminal's: what "
                                            "was ticked, and when it ended; null with none.")]
    sign_in: NotRequired[Annotated[JobSnap | None, F(
        "A sign-in waiting for the browser (its own slot beside the write jobs; Settings restores its phase from "
        "it); null when none.")]]
    blocks: Annotated[Blocks, F("What the running jobs keep from starting; the event `BlocksChanged` says it again "
                                "when it changes.")]


@shape
class JobEvents(TypedDict):
    """What `job_events` answers: a job's events from a position on (the window's follow of a job another process runs)."""
    events: Annotated[list[Any], F("The job's events from `after` on, as events.ts `HubEvent` objects (`{type, …fields}`), "
                                   "at most 500.")]
    next: Annotated[int, F("The position to ask from next: `after` plus the lines of the files delivered (a line that "
                           "is no event has its place but is not in `events`).", shown=False)]
    done: Annotated[bool, F("The job has ended and these were its last events.", shown=False)]
    status: Annotated[Literal["queued", "running", "stopping", "done", "lost"], F(
        "The job's status when it was read.", shown=False)]
    finished: Annotated[Any, F("The job's end, from its result.json, as the watch sends it (a `JobFinished` "
                                       "event object; `worker_lost` when it left no result); null until `done`.",
                                       shown=False)]


@shape
class Stopped(TypedDict):
    """What `stop`, `stop_refresh` and `stop_sign_in` answer."""
    stopped: Annotated[bool, F("Whether a job was running to stop.")]


# --- the Library ---

TrashReason = alias(
    "TrashReason",
    Literal["no_song", "no_file", "not_here", "away", "folder_missing", "check_open", "no_trash", "finder_refused",
            "trash_failed", "stopped"],
    doc="Why a song's file can't go to the Trash (`trash.REASONS`), the first that applies: `no_song`, `no_file`, "
        "`not_here` (its file isn't there now: Don't want it is its action), `away` (its drive isn't connected), "
        "`folder_missing`, `check_open` (an open rekordbox check), `no_trash` (its drive has no Trash); a run adds "
        "`finder_refused` (macOS did not let the app the step runs in ask Finder: Discjockey for the window, the "
        "terminal app for a command; the run stops), `trash_failed` (Finder could not "
        "move that file) and `stopped` (Stop came before its turn).")


@shape
class RowRemoval(TypedDict):
    """What a Library row's right-click offers to get rid of its song (issue 51, `views.removal_of`)."""
    action: Annotated[Literal["dont_want", "trash", "never"], F(
        "`dont_want`: the file waits as missing (Don't want it, `missing_files`); `trash`: the file is here (Move to "
        "Trash, `move_to_trash`); `never`: a playlist song without a file the sync plan holds (`never_download`, "
        "asks nothing).")]
    label: Annotated[str, F("The menu item's words (\"Don't want it…\", \"Move to Trash…\", \"Never download\").")]


@shape
class LibraryFilterChip(TypedDict):
    """One segment of the Library's filter strip."""
    key: Annotated[LibraryFilter, F("The filter `library` takes.", shown=False)]
    label: Annotated[str, F("The segment's words.")]
    count: Annotated[int, F("The rows it would list (`chips`).")]
    dot: Annotated[Quality | None, F("Its quality dot; null for All.", shown=False)]


@shape
class LibraryRow(TrackRow):
    """One row of the Library: a song's row with what the table needs. The user's own songs (the import) are in no
    folder: `folder` is empty and `in_playlists` false."""
    sound_checked: Annotated[bool, F(
        "False for an imported file whose sound is not judged yet (its quality is the codec's guess for now: the page "
        "says \"sound not checked yet\").")]
    file_state: Annotated[LibraryFileState, F(
        "Whether the row's file is there now, decided per watched folder (`file_missing` is the stored mark of a file "
        "that waits as missing, issue 43); a row that is not `here` does not play. `no_file`: a playlist song that "
        "has no file yet.")]
    away: Annotated[AwayMark | None, F(
        "Why the row's file isn't there to play, said in place of its quality badge; null for a file that is here and "
        "for a song without a file (`wait_mark` speaks for it).")]
    wait: Annotated[Literal["waiting", "not_found"] | None, F(
        "A song without a file: `waiting` (the sync has yet to get it, or its \"Is this the same song?\" question "
        "is open) or `not_found` (the sync found nothing usable); null for a row with a file.")]
    next_try: Annotated[str | None, F(
        "A `not_found` row: the day the sync looks again (ISO; due on and after it) or `next_sync` (never looked "
        "yet); null on every other row.", shown=False)]
    next_try_text: Annotated[str | None, F(
        "`next_try` in words (\"next try in 3 days\", \"tried again at the next sync\"); null without one.")]
    position: Annotated[int | None, F("The place in the playlist's read (playlist view only).")]
    place: Annotated[str | None, F(
        "The folder the file sits in, in the Folder column's words (a Library file says its playlist line or "
        "folder, a watched folder's file the folder and its crate); null: no file, or a playlist view's rows inside "
        "the playlist's own Library folder.")]
    subfolder: Annotated[str | None, F(
        "Folder views only: a watched folder's rows carry their crate's label (\"\" for a file directly in it), a "
        "crate's the folders below it (\"2019\" or \"A › B\"); null elsewhere.")]
    playlists: Annotated[list[str], F("The playlists whose read holds the song, in playlists.txt order; empty for a "
                                      "song only a file holds.")]
    in_missing_files: Annotated[bool, F(
        "To-do's Missing files group lists the song: true only for a row whose file waits as missing and that the "
        "group lists; false for every other row, and for a song whose Download again is asked.")]
    track_link: Annotated[TrackLink | None, F(
        "The song's page on its service, for the row menu's \"Open in {Service}\"; null: no page known.")]
    removal: Annotated[RowRemoval | None, F(
        "What the row's right-click offers to get rid of the song, last in the menu; null: nothing (its drive isn't "
        "connected, its folder isn't found, or a song without a file the sync plan lacks).")]
    in_todo: Annotated[bool, F(
        "The song is on the To-do list (the row menu's \"Open in To-do\"): in the group of its own state, not hidden, or "
        "as an open \"Is this the same song?\" question. A song listed only for a rekordbox check, in a duplicate "
        "group, as a CDJ file or under \"Other\" doesn't count; `summary.to_do` counts the first kind only.")]
    playable: Annotated[bool, F("The file is there to play (`file_state` is `here`).")]
    dim: Annotated[bool, F("The row's cover and title are dimmed: no playlist holds the song any more (never an own "
                           "file), or its file isn't there.")]
    dim_text: Annotated[str | None, F(
        "Why a row whose file is here is dimmed, for its title's tooltip; null on every other row (an away row and a "
        "song without a file say why in the Quality column).")]
    place_text: Annotated[str | None, F(
        "A playlist view's row whose file sits outside the playlist's own folder: \"in Techno 2019\", after the title; "
        "null elsewhere (the other views have the Folder column).")]
    playlists_text: Annotated[str | None, F("The names of `playlists`, joined by \", \"; null when none holds the song.")]
    playlists_more: Annotated[int, F("How many playlists beyond the first hold the song (0 for none or one).")]
    wait_mark: Annotated[WaitMark | None, F("A song without a file: its Quality column; null for a row with a file.")]
    no_file_text: Annotated[str | None, F(
        "A song without a file: the note of its details, what it waits for or what the sync found, when Qobuz looks "
        "again and what To-do offers; null for a row with a file.")]


# --- Move to Trash (issue 51) ---

@shape
class TrashFile(TypedDict):
    """One file the Move to Trash question lists."""
    name: Annotated[str, F("The file's name.")]
    place: Annotated[str, F("Where it is, in the Folder column's words.")]


@shape
class TrashNote(TypedDict):
    """The rekordbox part of the Move to Trash question."""
    title: Annotated[str, F("\"In your rekordbox collection\" or \"rekordbox not checked\".")]
    text: Annotated[str, F("What rekordbox will show, or why it could not be looked at.")]


@shape
class TrashConfirm(Confirm):
    """The Move to Trash question as the engine words it (`trash.confirm_for`), with the files that go: the plural for
    several."""
    files: Annotated[list[TrashFile], F("The files that will go, in order.")]
    note: Annotated[TrashNote | None, F("The rekordbox warning; null when rekordbox holds none of the files or this Mac "
                                        "has no rekordbox library.")]


@shape
class TrashPreviewItem(TypedDict):
    """One song of `move_to_trash_preview` (`trash.preview`)."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    file: Annotated[str, F("The file's name; empty when the song has no file.")]
    place: Annotated[str, F("Where the file is, in the Folder column's words.")]
    will: Annotated[bool, F("Whether the file goes now.")]
    reason: Annotated[TrashReason | None, F("Why not, null when `will`.")]
    words: Annotated[str, F("What happens (\"Goes to the Trash; never downloaded again\"), or the reason's sentence.")]
    never: Annotated[bool, F("The song goes on Never download (a song in a playlist); false for a song that will not run.")]
    upgrade_waiting: Annotated[bool, F("A parked better version waits; it is deleted with the song.")]
    in_rekordbox: Annotated[int | None, F("How many rekordbox tracks hold the file; null when rekordbox was not read "
                                          "or the file will not go.")]


@shape
class TrashRekordbox(TypedDict):
    """What `move_to_trash_preview` found in rekordbox's collection (read only)."""
    state: Annotated[Literal["ready", "none", "unreadable"], F(
        "`ready`: read; `none`: no rekordbox library on this Mac (or no file will go, so none was read); `unreadable`: "
        "it could not be read, or a writer holds it (`writing`).")]
    writing: Annotated[bool, F("Something that writes rekordbox's library holds it just now, so it was not opened.")]
    holding: Annotated[int, F("How many of the files that will go rekordbox's collection holds.")]


@shape
class TrashPreview(TypedDict):
    """`move_to_trash_preview`: what Move to Trash would do for these songs, one item per song in the order asked."""
    items: Annotated[list[TrashPreviewItem], F("One item per song.")]
    n: Annotated[int, F("How many will run.")]
    skipped: Annotated[int, F("How many will not.")]
    words: Annotated[str, F("The one line (\"Moves 2 files to the Trash; 1 is skipped.\").")]
    why_text: Annotated[str | None, F("When no file can go, the one reason all the songs share; else null.")]
    confirm: Annotated[TrashConfirm | None, F("The question for the songs that run; null when none runs.")]
    rekordbox: Annotated[TrashRekordbox, F("What rekordbox's collection holds of the files that will go.")]


@shape
class TrashItemResult(TypedDict):
    """One song of a finished `move_to_trash` job."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    state: Annotated[Literal["done", "skipped"], F("What became of it.")]
    reason: Annotated[TrashReason | None, F("Why it was skipped, null when done.")]
    words: Annotated[str | None, F("A done song's `will` sentence or a skipped song's reason sentence.")]
    trashed_to: Annotated[str | None, F(
        "Where the file went, an absolute path in the Trash (\"the Trash\" when Finder did not say where); null for a skip.")]


@shape
class TrashResult(TypedDict):
    """`JobFinished.result` of `move_to_trash`. Stop ends the job `stopped` and every song skipped ends it `changed`,
    each with this result kept."""
    results: Annotated[list[TrashItemResult], F("One row per song, in the order asked.")]
    done: Annotated[list[str], F("The keys of the songs whose file went to the Trash.", shown=False)]
    skipped: Annotated[list[str], F("The keys of the songs skipped.", shown=False)]
    words: Annotated[str, F("The one line in the past (\"Moved 2 files to the Trash; 1 is skipped.\").")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]


@shape
class LibrarySummary(TypedDict):
    """The folder at a glance, unaffected by the search and the filter. Only the rows with a file count."""
    tracks: Annotated[int, F("The songs with a file.")]
    lossless_share: Annotated[float | None, F("The share of the checked files that are lossless; null when none is "
                                              "checked.")]
    lossless_share_text: Annotated[str, F(
        "The line under the share: how many of the checked files are lossless (\"290 of 460 checked tracks\"), or why "
        "there is no share (\"lossless · none checked yet\"); a read playlist's also says its songs with a file "
        "(\"9 of 13 checked · 13 of 18 downloaded\").")]
    by_quality: Annotated[ByQuality, F("The checked files by quality class.")]
    by_quality_text: Annotated[str | None, F(
        "`by_quality` in words, ending in a read playlist's songs without a file (\"9 lossless · 2 weak · 5 "
        "waiting\"); null when there is neither.")]
    upgrades_ready: Annotated[int, F("Better versions waiting.")]
    to_do: Annotated[int, F("The view's files with something to do for their own state, not hidden (To-do's groups; "
                            "an open \"same song\" question doesn't count).")]
    not_lossless_in_todo: Annotated[int, F("How many of the `not_lossless` files are among the `to_do` ones (a "
                                           "lossless file with a better version waiting is in `to_do` only).")]
    to_do_text: Annotated[str | None, F(
        "`not_lossless_in_todo` beside \"Not lossless yet\", in words (\"all in To-do\", \"41 in To-do\", \"none in "
        "To-do\"); null when `not_lossless` is 0.")]
    to_do_tip_text: Annotated[str | None, F(
        "Why fewer of them are in To-do than are not lossless (files of your own in no playlist and hidden tracks "
        "aren't); null when all are, or none is not lossless.")]
    not_lossless: Annotated[int, F("The checked files that are not lossless (good lossy + weak + fake).")]


@shape
class LibrarySongs(TypedDict):
    """A read playlist's songs, before any search or filter."""
    listed: Annotated[int, F("How many distinct songs it lists (what the sidebar's `songs` counts).")]
    with_file: Annotated[int, F("How many of them have a file.")]


@shape
class LibraryAiffStopped(TypedDict):
    """The newest stopped `library:*` AIFF batch (Make all, a selection's Convert) with items left."""
    batch_id: Annotated[int, F("The batch's id.", shown=False)]
    left: Annotated[int, F("How many items are left (\"Resume · {left} left\").")]


LibraryEmptyKind = alias(
    "LibraryEmptyKind", Literal["library", "gone", "never_read", "empty", "search", "filter"],
    doc="Which empty state the Library shows instead of its table; its one button follows it: `library` Open Sync, "
        "`gone` All tracks, `never_read` and `empty` none, `search` Clear search, `filter` Show all.")


@shape
class Library(TypedDict):
    """One view of the library. A playlist or folder that is not there any more is no error: `empty` is `gone`, `rows`
    and `subtitle` are empty. An empty folder, and a playlist that was read and holds nothing, both have `empty`
    `no_match` even without search text."""
    title: Annotated[str, F("The view's name.")]
    summary: Annotated[LibrarySummary, F("The folder at a glance.")]
    folder: Annotated[str | None, F("The old `folder` argument: null (All tracks), `__not_in_playlist__`, a "
                                    "playlist's folder name or a folder's key.", shown=False)]
    view: Annotated[LibraryView, F(
        "What is answered, which may not be what was asked: a name no playlist has but a Library folder with files "
        "does, asked as a `playlist`, answers as `folder`.")]
    key: Annotated[str | None, F(
        "The playlist's folder name as playlists.txt spells it (as asked for one that is `gone`), or the folder's "
        "stored path (no trailing slash, so it equals the sidebar's `path`); null for All tracks and Not in a "
        "playlist.", shown=False)]
    folder_kind: Annotated[Literal["watched", "crate", "library"] | None, F(
        "Folder views: what the folder is (`library`: a Library/ folder); null: none of these (`empty` is `gone`).")]
    subtitle: Annotated[list[str], F("What the view is, as parts in order of importance, every count in it; empty "
                                     "when `gone`. The page's line is `header_subtitle`, made from these.")]
    chips: Annotated[dict[str, int], F("The row count of each `LibraryFilter` (`all` counts every row the table "
                                       "lists, a read playlist's songs without a file too, never `also`).")]
    rows: Annotated[list[LibraryRow], F("The rows of the view, searched and filtered.")]
    sort: Annotated[LibrarySort, F(
        "The order of `rows` and `also`, `-` in front for descending: the one asked for, else the view's default "
        "(`order` in a playlist, `artist` elsewhere; `order` never outside a playlist).")]
    also: Annotated[list[LibraryRow] | None, F("A playlist view: the files in the playlist's own Library folder whose "
                                               "song the playlist does not hold, by artist then title; null "
                                               "elsewhere.")]
    also_text: Annotated[str | None, F("The hint beside \"Also in this folder\"; null without `also` rows.")]
    also_count_text: Annotated[str | None, F("How many rows `also` lists (\"1,240\"), for the section's head; null "
                                             "without `also` rows.")]
    header_subtitle: Annotated[list[str], F(
        "The page's second line, most important part first (the page drops the last parts first when it is too long "
        "and keeps the first whole): `subtitle`, but a read playlist's count says \"13 of 18 downloaded\" while the "
        "view has no file, and leaves the header while it has one (the filter strip says it there); empty when "
        "`gone`.")]
    filters: Annotated[list[LibraryFilterChip], F(
        "The filter strip in its order; Fake only while it counts a row (after the search) or is the filter asked "
        "for.")]
    has_subfolders: Annotated[bool, F(
        "A watched folder or a crate with a row in a folder inside it (its Subfolder column): a hidden crate or a "
        "watched folder inside it counts.",
        shown=False)]
    too_many_text: Annotated[str | None, F(
        "A watched folder with more folders with music than the sidebar lists: why it shows as one row, and where to "
        "choose; null otherwise.")]
    songs: Annotated[LibrarySongs | None, F(
        "A read playlist's songs: how many it lists and how many have a file; null elsewhere and while never read. "
        "The page words \"13 of 18 downloaded\".")]
    read_at: Annotated[str | None, F("A playlist view: when its read was made; null: never read, and in other "
                                     "views.")]
    enabled: Annotated[bool | None, F("A playlist view: whether its line is switched on; null elsewhere.")]
    service: Annotated[PlaylistService | None, F("A playlist view: its service; null elsewhere.")]
    aiff_stopped: Annotated[LibraryAiffStopped | None, F(
        "The newest stopped `library:*` AIFF batch with items left: the header's \"Resume · {left} left\"; null "
        "when none.")]
    actions: Annotated[list[Action], F(
        "The view's buttons (`Action`): `make_aiff`, or `batch_resume` while a `library:*` batch is stopped; empty while "
        "`has_any_file` is false, and for a view that is `gone` or an empty library.")]
    empty: Annotated[EmptyKind | None, F("Why the page has nothing to show (`gone` adds to the usual words), or "
                                         "null.")]
    empty_text: Annotated[str | None, F(
        "The headline of the empty state; with `empty_kind` null and `also` rows, the one line that stands for the "
        "playlist's own empty part of the table; null when `rows` has any.")]
    empty_body_text: Annotated[str | None, F("The empty state's second line; only `never_read` has one.")]
    empty_kind: Annotated[LibraryEmptyKind | None, F("The empty state shown instead of the table; null when the table "
                                                     "shows.", shown=False)]
    gone: Annotated[bool, F("The playlist or folder isn't there any more.", shown=False)]
    library_empty: Annotated[bool, F(
        "The whole library holds no file yet, also while a playlist lists songs that wait (the first-run state is "
        "`empty_kind` `library`).", shown=False)]
    has_files: Annotated[bool, F(
        "The view's own rows hold at least one file, before any search or filter; a file under \"Also in this folder\" "
        "does not count.", shown=False)]
    has_any_file: Annotated[bool, F(
        "The view's rows or its \"Also in this folder\" hold at least one file, before any search or filter: whether "
        "`--all --in <view>` has a file to act on.", shown=False)]
    never_read: Annotated[bool, F("A playlist that is there but was in no read yet.", shown=False)]


# --- the playlists page ---

@shape
class PlaylistInfo(TypedDict):
    """What the service says of a playlist; null on the row until it was read (refresh or add_playlist)."""
    name: Annotated[str, F("The playlist's name.")]
    owner_name: Annotated[str, F("Its owner; empty when the name already says it (a SoundCloud likes list is named "
                                 "\"{username}'s likes\").")]
    yours: Annotated[bool, F("Whether it is the user's own.")]
    collaborative: Annotated[bool, F("Whether it is collaborative.")]
    readable: Annotated[bool, F("Whether the service shows its tracks.")]
    image_url: Annotated[str | None, F("Its picture; null when none.", shown=False)]
    track_count: Annotated[int | None, F("How many tracks it has; null when the service gives no count (a SoundCloud "
                                         "likes list: the row's `tracks` is then what the read found).")]
    hint: Annotated[str, F("The words of the row's service for a playlist it will not show (always set once info "
                           "is).")]


@shape
class PlaylistRow(TypedDict):
    """One line of playlists.txt on the playlists page (top = highest priority)."""
    place: Annotated[int, F("The line's place in your playlists, from 1 at the top: the number `--at`, `--to` and the "
                            "undo words take.", shown=False)]
    folder: Annotated[str, F("The playlist's folder name.")]
    link: Annotated[str, F("The playlist's link.")]
    playlist_id: Annotated[str | None, F(
        "The playlist's ref (a Spotify id stays bare, every other service's is `<service>:<id>`); the page keys rows "
        "by it.", shown=False)]
    service: Annotated[PlaylistService, F("The row's service.")]
    service_name: Annotated[str, F("Its name (Spotify, Qobuz, SoundCloud, YouTube Music).")]
    enabled: Annotated[bool, F("Whether the line is switched on.")]
    info: Annotated[PlaylistInfo | None, F("What the service says; null until it was read.")]
    tracks: Annotated[int | None, F("The tracks found; null when neither the tracks nor the playlist's count were "
                                    "read (the row then shows no count).")]
    quality: Annotated[ByQuality, F("Its songs by quality class: always the five counts, all 0 while the tracks were "
                                    "not read (a switched-off playlist is never read).")]
    needs_setting: Annotated[SettingKey | None, F(
        "A listed Liked music line while Settings' choice is off (or no YouTube login): the choice it needs, else "
        "null.")]
    info_text: Annotated[str, F(
        "The row's line while it is switched on: what its Settings choice needs, \"not read yet\", the service's "
        "hint for a playlist it won't show, else \"name\" · owner.")]
    info_tone: Annotated[Tone, F("`problem` when `info_text` is the service's hint, else `muted`.")]
    setup_text: Annotated[str, F(
        "Setup's line for the saved row: \"switched off · files stay\" when it is off, else `info_text` and, for a "
        "playlist that was read, can be read, needs no setting and has a count, \" · {n} tracks\".")]
    setup_tone: Annotated[Tone, F("`muted` when the row is switched off, else as `info_tone`.")]
    off_text: Annotated[str, F("What the row says while it is switched off: \"switched off · files stay\".")]
    lossless_text: Annotated[str | None, F("\"{lossless} of {n} lossless\" over `quality`; null while it counts "
                                          "no track.")]
    remove_confirm: Annotated[Confirm, F("The question before the row leaves the list: its files stay in the saved "
                                         "folder (not in an unsaved rename).")]


@shape
class PlaylistTrack(TypedDict):
    """A track on the playlists page."""
    track_id: Annotated[str, F("The song's id.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    cover_url: Annotated[str | None, F("The cover.", shown=False)]
    downloaded: Annotated[bool, F("Whether it has a file yet.")]
    quality: Annotated[Quality, F("The colour class.")]
    quality_label: Annotated[str | None, F("The words next to the colour; null without a state entry.")]
    never: NotRequired[Annotated[bool, F("The user left it out of the sync (\"never download\").")]]
    badge: Annotated[bool, F("Whether the row shows its quality badge: it has a file and a `quality_label`.")]
    note_text: Annotated[str | None, F("What a row with no badge says: \"never download\" when the user left the song "
                                       "out, else \"not downloaded yet\" while it has no file; null with a badge, or "
                                       "with a file the quality is not known of.")]


@shape
class PlaylistOverlap(PlaylistTrack):
    """A track that is in several switched-on playlists."""
    folders: Annotated[list[str], F("The playlists' folders, in list order.")]
    lands_in: Annotated[str, F("The first of them: where the file goes.")]


@shape
class OverlapGoTo(TypedDict):
    """A folder some of an overlap card's tracks land in."""
    to: Annotated[str, F("The folder.")]
    count: Annotated[int, F("How many of the card's tracks land in it.")]


@shape
class OverlapCard(TypedDict):
    """One switched-on playlist that loses tracks to a higher one."""
    folder: Annotated[str, F("The playlist's folder.")]
    go_to: Annotated[list[OverlapGoTo], F("The folders its tracks land in, in list order, with how many each.")]
    tracks: Annotated[list[PlaylistOverlap], F("The tracks it loses, in the backend's order.")]
    split: Annotated[bool, F("Whether they land in more than one folder (each track then names its `lands_in`).")]
    hint_text: Annotated[str, F("\"lands in {to}\" for one folder, else \"{n} in {to} · …\".")]


@shape
class PlaylistsTidy(TypedDict):
    """The tidy-up's badge."""
    waiting: Annotated[int, F("Files a tidy-up ticks by default (`planner.out_of_place`: files the playlist order "
                              "puts elsewhere, not placed by the user): the \"Tidy up files\" badge; 0 while there "
                              "is no playlist (nothing to tidy into).")]
    blocked: Annotated[bool, F("Whether \"Tidy up files\" cannot run: there is no playlist.")]
    blocked_text: Annotated[str | None, F("Why, when it is blocked (\"Add a playlist first.\"), else null.")]


@shape
class Playlists(TypedDict):
    """The playlists page."""
    version: Annotated[str, F("The playlists file's version: must be sent to `save_playlists`.", shown=False)]
    problem: Annotated[str | None, F("What the sync would say about the file; null when nothing.")]
    rows: Annotated[list[PlaylistRow], F("Every line, top = highest priority.")]
    overlaps: Annotated[list[PlaylistOverlap], F("For the panel when nothing is unsaved: each track that is in "
                                                 "several switched-on playlists.")]
    overlap_count: Annotated[int, F("How many tracks are in several switched-on playlists: the length of `overlaps` "
                                    "(a track held by three folders is in two `overlap_cards`, so the cards cannot "
                                    "give it).")]
    overlap_unit: Annotated[str, F("The unit beside `overlap_count`: \"track\", \"tracks\".")]
    overlap_text: Annotated[str, F("What `overlap_count` counts: \"in several playlists, downloaded once\" once there "
                                   "are some, else \"in several playlists\".")]
    rows_text: Annotated[str, F("How many lines `rows` has, in words: \"1 playlist\", \"3 playlists\".")]
    overlap_cards: Annotated[list[OverlapCard], F("`overlaps` by the playlist that loses them: one card per "
                                                  "switched-on playlist that gives tracks to a higher one, in list "
                                                  "order.")]
    empty: Annotated[EmptyKind | None, F("Why the page has nothing to show, or null.")]
    tidy: Annotated[PlaylistsTidy, F("The tidy-up's badge and whether it can run.")]


# --- Download limits ---

@shape
class Assessment(TypedDict):
    """What a daily limit means."""
    level: Annotated[int, F("The zone's place, 1 (careful) to 5 (risky).")]
    label: Annotated[str, F("The zone's name (careful, normal, faster, fast, risky).")]
    tone: Annotated[MarkTone, F("The zone's colour: careful and normal good, faster and fast warn, risky problem.")]
    title_text: Annotated[str, F("The verdict's title in words (\"The recommended pace\").")]
    sub_text: Annotated[str, F("What the verdict means, in words.")]


@shape
class ExtraOption(TypedDict):
    """One amount the \"Extra just for today\" control offers."""
    amount: Annotated[int, F("The extra, 0 for none.")]
    label: Annotated[str, F("The control's words: \"None\" for 0, else \"+5\".")]


@shape
class LimitCompare(TypedDict):
    """A what-if number beside the saved one: \"2\" \"days\" instead of 3 days."""
    value_text: Annotated[str, F("The number: \"2\", \"~16\".")]
    unit_text: Annotated[str, F("Its unit: \"day\", \"days\", \"min\", \"h\".")]
    was_text: Annotated[str | None, F("What it replaces, \"instead of 3 days\"; null when the words are equal.")]
    better: Annotated[bool, F("Whether it is better than the saved one: fewer days, a shorter run.")]


@shape
class WhatIf(TypedDict):
    """\"What N per day means\" while the slider moves (no write). For an account behind Qobuz `days_to_load` is
    null."""
    limit: Annotated[int, F("The daily limit asked, 1 to 500.")]
    extra_today: Annotated[int, F("The one-time extra for today, 0 to 200.")]
    assessment: Annotated[Assessment, F("What the limit means.")]
    allowance_today: Annotated[int, F("Today's allowance at this limit.")]
    remaining_today: Annotated[int, F("What would be left of it today.")]
    days_to_load: Annotated[int | None, F("Days the rest of the downloads takes; null for an account behind Qobuz or "
                                          "before a read.")]
    run_minutes: Annotated[int, F("How long a run takes, in minutes.")]
    days_compare: Annotated[LimitCompare | None, F("The days next to the saved setting's; null when this or the saved "
                                                   "`days_to_load` is null.")]
    days_to_load_text: Annotated[str | None, F("Why there is no number of days (`days_compare` null): \"set by Qobuz\" "
                                               "for an account behind Qobuz, else \"nothing to load\"; else null.")]
    run_compare: Annotated[LimitCompare, F("The run's length next to the saved setting's (the saved setting's own "
                                           "answer compares with itself: `was_text` null).")]


@shape
class SignalBase(TypedDict):
    """A warning sign without its kind: `new` is after the last \"Got it\"."""
    time: Annotated[str, F("When it happened, an ISO time.")]
    message: Annotated[str, F("What happened, in words.")]
    new: Annotated[bool, F("After the time in settings.json `warnings_seen[service]`, or never marked.")]
    clears_in: Annotated[int, F("Days until it leaves the 14 days (1 = tomorrow).")]


@shape
class Signal(SignalBase):
    """A warning sign of a YouTube or SoundCloud account (or any service)."""
    kind: Annotated[AnySignalKind, F("What kind of sign it is.")]


@shape
class UsageDay(TypedDict):
    """One day of a service's use."""
    date: Annotated[str, F("The day, an ISO date.")]
    used: Annotated[int, F("Downloads that counted that day.")]
    zone: Annotated[str, F("The name of the zone `used` falls in (0 falls in careful).")]
    tone: Annotated[MarkTone, F("That zone's colour.")]
    today: Annotated[bool, F("Whether it is today, the last day.")]
    label_text: Annotated[str, F("The label under the bar: \"today\" or the day of the month.")]
    tooltip_text: Annotated[str, F("The bar's tooltip: \"18 Oct · 3 downloads · careful\" (no zone for 0), with the "
                                   "year only for another year than today's (\"30 Dec 2025 · ...\").")]


UsageZone = TypedDict("UsageZone", {
    "name": Annotated[str, F("The zone's name (careful, normal, faster, fast, risky).")],
    "from": Annotated[int, F("Its first limit.")],
    "to": Annotated[int, F("Its last limit.")],
    "tone": Annotated[MarkTone, F("Its colour: careful and normal good, faster and fast warn, risky problem.")],
    "range_text": Annotated[str, F("The limits it covers: \"≤ 40\", \"41–60\", \"> 100\".")],
})
shape(UsageZone)


@shape
class UsageSetting(TypedDict):
    """The setting and what the slider offers."""
    limit: Annotated[int, F("The daily limit.")]
    extra_today: Annotated[int, F("The one-time extra for today.")]
    recommended: Annotated[int, F("The recommended limit (60 Qobuz, 30 YouTube, 60 SoundCloud).")]
    zones: Annotated[list[UsageZone], F("The five zones (Qobuz and SoundCloud: careful 1–40, normal 41–60, faster "
                                        "61–79, fast 80–100, risky 101–500; YouTube: careful 1–20, normal 21–30, "
                                        "faster 31–45, fast 46–60, risky 61–500).")]
    min: Annotated[int, F("The smallest limit.")]
    max: Annotated[int, F("The largest limit.")]
    extra_max: Annotated[int, F("The largest extra for today.")]
    extra_options: Annotated[list[ExtraOption], F("The amounts the extra control offers: 0, 5, 10, 20, 40 and the saved "
                                                  "extra, none above `extra_max`, ascending.")]


@shape
class LimitBacklog(TypedDict):
    """The backlog card: the tracks still to load and when they are done at the saved limit."""
    count: Annotated[int | None, F("The tracks still to load; null for an account behind Qobuz (Qobuz sets the "
                                   "pace).")]
    unit_text: Annotated[str, F("\"track\" or \"tracks\"; empty when the number is not known.")]
    line_text: Annotated[str, F("When it is done: \"done today\", \"about 3 days at 60 a day\", \"Nothing waiting to "
                                "download\", \"Qobuz sets the pace\".")]
    done: Annotated[bool, F("Whether nothing waits or it all fits today.")]


@shape
class LimitSignalRow(TypedDict):
    """One kind of warning sign of a service: what happened, or that it never did. The rows of the kinds that happened
    come first, newest sign first; when two have their newest sign in the same minute, the later kind of the service's
    order comes first (the pause above the refusal that caused it)."""
    kind: Annotated[AnySignalKind, F("The kind of sign.")]
    ok: Annotated[bool, F("True when nothing of this kind happened in the 14 days.")]
    title: Annotated[str, F("The row's title: \"Download refused\", or \"No refused downloads\" when it is quiet.")]
    count: Annotated[int, F("How many signs of this kind; 0 when quiet.")]
    latest_text: Annotated[str | None, F("The newest sign: \"18 Oct 21:54 · <message>\", with the year only for another "
                                         "year than today's (\"30 Dec 2025 21:54 · ...\"); null when quiet.")]
    new: Annotated[bool, F("Whether any is after the last \"Got it\".")]
    clears_in: Annotated[int | None, F("Days until the kind leaves the 14 days (1 = tomorrow); null when quiet.")]
    clears_text: Annotated[str | None, F("\"clears tomorrow\", \"clears in 9 days\"; null when quiet.")]
    tone: Annotated[MarkTone, F("The mark's colour: good when quiet, problem for a pause that holds today, else warn.")]


@shape
class LimitSuggestion(TypedDict):
    """A slower limit to try, after new signs of going too fast."""
    limit: Annotated[int, F("The limit to try: the top of the careful zone.")]
    text: Annotated[str, F("Why: \"Qobuz refused 2 downloads this week.\"")]
    tone: Annotated[MarkTone, F("The mark's colour: problem while the service is paused, else warn.")]


@shape
class UsageBase(TypedDict):
    """What every service's page has: today, the last 14 days, the setting, its meaning and the last download."""
    today: Annotated[Budget, F("Today's numbers.")]
    days: Annotated[list[UsageDay], F("The last 14 days, oldest first.")]
    setting: Annotated[UsageSetting, F("The setting and what the slider offers.")]
    assessment: Annotated[Assessment, F("What the limit means.")]
    what_if: Annotated[WhatIf, F("What the saved limit means, in the answer of `limits_what_if`.")]
    last_download: Annotated[str | None, F("When the last download that counted toward the limit was, an ISO time "
                                           "(any day); null if none yet.")]


@shape
class ServiceUsage(UsageBase):
    """The Download limits page of one set-up service."""
    service: Annotated[Service, F("The service.")]
    name: Annotated[str, F("Its name for the page.")]
    behind: Annotated[str | None, F("\"Qobuz\" for an account behind Qobuz (it only gets the tracks Qobuz lacks), "
                                    "else null.")]
    still_to_load: Annotated[StillToLoad, F("The downloads still to do.")]
    signals: Annotated[list[Signal], F("The warning signs of the last 14 days.")]
    signal_summary: Annotated[dict[str, int], F(
        "A count for every `AnySignalKind` of the service: Qobuz login_failed, search_failed, download_rejected, "
        "preview_only, duration_mismatch, auto_stop; YouTube cookies_unreadable, bot_check, rate_limited, refused, "
        "premium_missing, download_rejected, auto_stop; SoundCloud the same without bot_check.")]
    paused: Annotated[bool, F("Whether the service is paused (its card's value).")]
    left_today: Annotated[int, F("What is left of today's allowance; 0 while paused.")]
    today_text: Annotated[str, F("Where today's allowance comes from: \"60 + 20 carried over\", \"60 + 10 extra\", "
                                 "\"60 a day\".")]
    last_download_text: Annotated[str | None, F("\"last download 21:47\" (today) or \"last download 18 Oct\"; null "
                                                "before the first.")]
    backlog: Annotated[LimitBacklog, F("The backlog card.")]
    days_used: Annotated[int, F("Downloads in the last 14 days.")]
    days_used_text: Annotated[str, F("\"37 downloads\", \"1 download\".")]
    warning_kinds: Annotated[int, F("How many kinds of warning sign happened in the 14 days.")]
    any_new: Annotated[bool, F("Whether any warning sign is after the last \"Got it\".")]
    signals_tone: Annotated[CardTone, F("The warning-signs card's colour: problem while paused, warn when any is new, "
                                    "else default.")]
    signals_seen_tone: Annotated[CardTone, F("What \"Got it\" leaves it at: problem while paused, else default.")]
    signals_by_kind: Annotated[list[LimitSignalRow], F("One row per kind of the service: the kinds that happened "
                                                       "first (newest sign first), then the quiet ones in the "
                                                       "service's order.")]
    watched_text: Annotated[str, F("What Discjockey watches: every kind's quiet title joined with \" · \", ending "
                                   "with a full stop.")]
    suggestion: Annotated[LimitSuggestion | None, F("A slower limit to try at the saved limit; null when there is "
                                                    "none.")]


@shape
class Limits(TypedDict):
    """The Download limits page."""
    service: Annotated[Service, F("The service the page is for.")]
    cards: Annotated[list[LimitCard], F("Always all three services in quality order.")]
    usage: Annotated[ServiceUsage | None, F("The page of that service; null when it is not set up.")]
    default_service: Annotated[Service, F("The service the page opens on without one asked for: the first set-up "
                                          "service in quality order, else Qobuz.")]
    any_set_up: Annotated[bool, F("Whether any service is set up.")]


@shape
class Runs(TypedDict):
    """The run history."""
    runs: Annotated[list[RunSummary], F("The runs, newest first.")]


@shape
class RunAnswer(TypedDict):
    """One run's end screen."""
    run: Annotated[RunDetail, F("The run.")]


@shape
class Spectrum(TypedDict):
    """A file's spectrum. `data` is `cols * bands` bytes row by row in time, each row low to high frequency (band width
    `max_hz / bands`): byte v is `floor_db * (1 - v / 255)` dB (0 dB = the loudest cell)."""
    cols: Annotated[int, F("How many columns (time steps).")]
    bands: Annotated[int, F("How many frequency bands.")]
    max_hz: Annotated[int, F("The highest frequency.")]
    duration_s: Annotated[float, F("The file's length in seconds.")]
    floor_db: Annotated[float, F("The quietest dB the bytes show.")]
    data: Annotated[str, F("The matrix, base64.", shown=False)]
    waveform: Annotated[str, F(
        "Base64 of `cols` bytes, one per column (the same columns as the matrix): the largest sample anywhere in that "
        "column's stretch of the track, 0 = silence, 255 = the loudest column, linear; for the mini player's bars.",
        shown=False)]
    which: Annotated[Which, F("Which file it is of.")]
    cutoff_hz: Annotated[int | None, F("The measured cutoff in Hz, where to draw the cutoff line; null: none (always "
                                       "for the parked version).")]


@shape
class SpectrumAnswer(TypedDict):
    """A file's spectrum."""
    spectrum: Annotated[Spectrum, F("The spectrum.")]


# --- results of the jobs ---

@shape
class RefreshResult(TypedDict):
    """The result of the playlists read (`refresh`)."""
    actions: Annotated[int, F("How many actions the new plan has.")]
    read_id: Annotated[str, F("The read this stored (`read:<n>`). A read that could not be stored ends the job "
                              "`failed` instead (the plan is derived from the stored read).")]


@shape
class SyncResult(TypedDict):
    """The result of a sync (`start_sync`); a crashed sync carries one too: `exit_code` 1, `report` its crash note."""
    exit_code: Annotated[int, F("How the run ended: 0 well, 130 stopped.")]
    report: Annotated[str, F("The report's absolute .md path.", shown=False)]
    actions: Annotated[int, F("How many actions it ran; 0 when it crashed before the plan.")]
    new_since_plan: Annotated[list[str], F("The actions the run's fresh plan has that the plan you started from did not, "
                                           "by their ids in the fresh plan; left for the next sync.")]


@shape
class SaveLimitsResult(TypedDict):
    """The result of `save_limits`."""
    service: Annotated[Service, F("The service.")]
    limit: Annotated[int, F("The daily limit saved.")]
    extra_today: Annotated[int, F("The extra for today saved.")]


@shape
class WarningsSeenResult(TypedDict):
    """The result of `mark_warnings_seen` (\"Got it\")."""
    service: Annotated[Service, F("The service.")]
    seen_until: Annotated[str, F("The time saved: its signals up to then are no longer `new`.")]


@shape
class ScanResult(TypedDict):
    """What one library scan found (`rescan_library`, `library scan --json`; issue 43): a file the scan does not see
    waits as missing, never decided by one scan."""
    moved: Annotated[int, F("Files found in another folder.")]
    new: Annotated[int, F("New files.")]
    gone: Annotated[int, F("Index rows of nobody's file, dropped.")]
    missing: Annotated[int, F("Songs whose file was not found at this scan.")]
    back: Annotated[int, F("Missing files seen again.")]
    changed: Annotated[int, F("Audio replaced outside Discjockey.")]
    copies: Annotated[int, F("Copies of a file found.")]


@shape
class ScopeCollection(TypedDict):
    """A playlist or folder left out of the Sync."""
    target: Annotated[str, F("`playlist:<ref>` or `folder:<path>`: what `set_sync_scope` takes.", shown=False)]
    name: Annotated[str, F("Its name: the playlists.txt line's folder name, or the last part of the folder's path; the "
                           "target itself when no line or folder has it any more (a folder on a drive that is away "
                           "comes back).")]


@shape
class ScopeKind(TypedDict):
    """A weekly kind switched off."""
    kind: Annotated[Literal["retry", "weekly"], F("The kind: `retry` (Not found last time) or `weekly` (Weekly checks).",
                                                    shown=False)]
    label: Annotated[str, F("Its words.")]


@shape
class SyncScope(TypedDict):
    """The Sync scope (`sync_scope`; the result of `set_sync_scope`, the scope as saved): what the sync leaves out.
    Nothing listed means everything is on."""
    off: Annotated[list[ScopeCollection], F("The playlists and folders switched off, in the order they were switched.")]
    weekly_off: Annotated[list[ScopeKind], F("The weekly kinds switched off.")]


ANSWERS: dict[str, str] = {
    "move_to_trash_preview": "TrashPreview", "move_to_trash": "TrashResult",
    "sync_scope": "SyncScope", "set_sync_scope": "SyncScope",
    "dashboard": "Dashboard", "sidebar": "Sidebar", "library": "Library", "sync_preview": "SyncPreview", "sync_outlook": "SyncOutlook",
    "job_status": "JobStatus", "job_events": "JobEvents", "playlists": "Playlists", "limits": "Limits", "limits_what_if": "WhatIf",
    "runs": "Runs", "run": "RunAnswer", "spectrum": "SpectrumAnswer", "stop_refresh": "Stopped", "stop": "Stopped",
    "stop_sign_in": "Stopped", "set_crate_shown": "CrateSaved",
    "set_crates_shown": "CratesSaved", "refresh": "RefreshResult", "start_sync": "SyncResult",
    "save_limits": "SaveLimitsResult", "mark_warnings_seen": "WarningsSeenResult", "rescan_library": "ScanResult",
}
RESULTS: dict[str, str] = {
    "trash": "TrashResult", "set_sync_scope": "SyncScope",
    "refresh": "RefreshResult", "sync": "SyncResult", "save_limits": "SaveLimitsResult",
    "mark_warnings_seen": "WarningsSeenResult", "scan": "ScanResult",
}

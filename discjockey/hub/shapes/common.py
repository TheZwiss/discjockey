"""The shapes every area uses (issue 39, phase 2): the words of a problem, the quality classes, a song's row, a report
line, a failed answer. The meanings are those of `docs/hub-bridge-contract.md`, "Shared shapes". The area modules
declare their own shapes on top of these.

`ANSWERS` maps a bridge or command-line method to the shape of its answer without `ok`; `RESULTS` maps a job kind to
the shape of its `JobFinished.result` (a J method is mapped to that result shape). Here only `freshness`."""
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from .kernel import F, alias, shape

ProblemKind = alias(
    "ProblemKind",
    Literal["busy", "console", "sync_running", "not_set_up", "login_expired", "offline", "playlist_unreadable",
            "config_invalid", "qobuz_login_failed", "login_failed", "changed", "refused", "failed", "stopped",
            "protected", "crashed", "no_library", "setting_off", "exists", "rekordbox_open"],
    const="PROBLEM_KINDS",
    doc="Why an answer is not ok. The window reads `kind` and shows `message`; the command line maps each kind to an "
        "outcome (`outcomes.KIND_OUTCOME`). The command line's own `bad_args` is sent only to it.")
FailKind = alias(
    "FailKind",
    Literal["busy", "console", "sync_running", "not_set_up", "login_expired", "offline", "playlist_unreadable",
            "config_invalid", "qobuz_login_failed", "login_failed", "changed", "refused", "failed", "stopped",
            "protected", "crashed", "no_library", "setting_off", "exists", "rekordbox_open", "bad_args"],
    doc="The `kind` of a failed answer: a `ProblemKind`, or `bad_args` for what only the command line sends (a typed "
        "id or word that names nothing). The window sends what makes one in one case, `edit_favourites` with a place "
        "that went away since the sidebar was read, and shows its `message`; any other it shows as `crashed`.")
Quality = alias(
    "Quality", Literal["lossless", "good_lossy", "weak", "fake", "missing"], const="QUALITIES",
    doc="A song's colour class: lossless green, good_lossy yellow, weak red (cutoff 17 kHz or less), fake purple, "
        "missing red.")
EmptyKind = alias(
    "EmptyKind",
    Literal["no_playlists", "not_set_up", "empty_library", "no_preview", "up_to_date", "no_match", "all_lossless",
            "all_hidden", "nothing_here", "gone"],
    doc="Why a page has nothing to show (a first-run or empty state), or null when it has something.")
PlaylistService = alias(
    "PlaylistService", Literal["spotify", "qobuz", "soundcloud", "youtube_music"],
    doc="A playlist service (`sources.py`): the one a playlist row, a link or a problem belongs to.")
SettingKey = alias(
    "SettingKey", Literal["read_liked_music"],
    doc="A choice in Settings that a read needs (its key in settings.json): `setting_off` names it in `setting`.")
FailOutcome = alias(
    "FailOutcome", Literal["failed", "bad_args", "busy", "needs_person", "stopped", "refused"],
    doc="The command line's outcome of a problem (`outcomes.KIND_OUTCOME`).")
ProblemGoto = alias(
    "ProblemGoto",
    Literal["retry", "report", "setup", "setup_music", "playlists", "settings_spotify", "settings_qobuz",
            "settings_soundcloud"],
    doc="Where a problem's button leads: `retry` asks again, `report` opens the run's report, `setup` and "
        "`setup_music` Setup (its music step), `playlists` the Playlists page, `settings_*` that service's Settings row.")
LibraryFilter = alias(
    "LibraryFilter", Literal["all", "lossless", "good_lossy", "weak", "fake", "upgrade_ready"],
    doc="Which songs the Library lists.")
LibrarySort = alias(
    "LibrarySort",
    Literal["title", "-title", "artist", "-artist", "length", "-length", "source", "-source", "quality", "-quality",
            "added", "-added", "folder", "-folder", "order", "-order"],
    doc="The Library's order: a column name, `-` in front for descending. `order` is a playlist's own order (its read "
        "record's); the engine's default there, and `artist` elsewhere.")
TodoFilter = alias(
    "TodoFilter",
    Literal["all", "rekordbox_check", "missing_file", "same_song", "duplicate", "upgrade_ready", "cdj", "not_found",
            "weak", "good_lossy", "fake", "other"],
    doc="A To-do group, or `all`.")
Which = alias("Which", Literal["current", "upgrade"],
              doc="Which file of a song: the one in the library now, or the parked better version.")
Status = alias(
    "Status", Literal["lossless", "not_lossless", "fake_lossless", "missing"],
    doc="What the sound check made of a file.")
Source = alias(
    "Source", Literal["qobuz", "youtube_music", "soundcloud", "youtube", "manual"],
    doc="Where a file came from; `manual` is a file the user bought or owns.")
SourceHow = alias(
    "SourceHow", Literal["exact", "isrc", "name", "upload", "fallback", "chosen"],
    doc="How a download's source was found (the engine's `source_how`): the exact Qobuz track, its ISRC, a name "
        "search, the playlist's own upload, the fallback search, or picked by the user.")
ErrorKind = alias(
    "ErrorKind", Literal["network", "qobuz", "other", "not_found"],
    doc="What kind of error a report line holds (errors: network, qobuz or other; a song nobody has: not_found).")

ActionId = alias(
    "ActionId",
    Literal["make_aiff", "batch_resume", "convert", "rename", "todo", "search_candidates", "reject_current",
            "add_bought_file", "show_in_finder", "hide", "upgrade", "upgrade_all", "rekordbox_checked", "undo_upgrade"],
    doc="The catalogue method a button (`Action.id`) calls. The one list.")

Tone = alias(
    "Tone",
    Literal["good", "warn", "problem", "none", "info", "muted", "accent", "default", "danger", "quiet", "primary"],
    const="TONES",
    doc="The colour word of a mark, a card or a button, the one list every shape uses: `good` green, `warn` yellow, "
        "`problem` red, `none` and `muted` grey, `info` and `accent` blue, `default` the plain look, `danger` a "
        "button that destroys, `primary` the main button, `quiet` the plain button.")
MarkTone = alias(
    "MarkTone", Literal["good", "warn", "problem"],
    doc="The colour of a status mark: `good` green, `warn` yellow, `problem` red. A subset of `Tone` for a field whose "
        "mark has no other colour, so the window passes it to the mark as sent.")
StateTone = alias(
    "StateTone", Literal["good", "warn", "problem", "none"],
    doc="The colour of a state's mark when `none` (no mark) is one of them: `good`, `warn`, `problem` or `none`. A subset "
        "of `Tone` for the marks of an account, a ladder chip, a Settings row and Spotify, so the window draws only "
        "what the engine sends.")
CardTone = alias(
    "CardTone", Literal["good", "warn", "problem", "default"],
    doc="The colour of a card's frame: a `MarkTone`, or `default` for the plain look. A subset of `Tone`.")
OutcomeTone = alias(
    "OutcomeTone", Literal["kept", "step", "lost", "file"],
    doc="What a line of a confirmation promises: what is kept, a step that follows, what is lost, or the file's own "
        "fate.")


@shape
class PlaylistLine(TypedDict):
    """One line of playlists.txt as the window edits it."""
    folder: Annotated[str, F("The playlist's folder name in the library.")]
    link: Annotated[str, F("The playlist's link.")]
    enabled: Annotated[bool, F("Whether the line is switched on; a switched-off line is left out of the sync.")]


@shape
class TextPart(TypedDict):
    """One piece of a sentence with emphasis (`<fact>_parts`): the pieces joined are the sentence."""
    text: Annotated[str, F("The words of this piece.")]
    strong: Annotated[bool, F("Whether the piece is set in bold.")]


@shape
class Outcome(TypedDict):
    """One line of what a confirmation says will happen."""
    tone: Annotated[OutcomeTone, F("What kind of promise it is.")]
    text: Annotated[str, F("The line, in words.")]


@shape
class Action(TypedDict):
    """A button the answer offers. Every list of them (`hub/actions.py` builds them) keeps these rules:

    1. `id` is the catalogue method the button calls (`ActionId`).
    2. An id stands once in a list: two buttons of one method that differ in an argument are named fields, not two rows.
    3. The order is the order drawn: a page draws the ids it has a place for, leaves out the rest and never sorts.
    4. At most one `primary` in a list, the filled button while no decision stands; a decision's foot has its own.
    5. An action that makes no sense for the song is not in the list; one that only has to wait is there, `blocked`,
       with its reason in `blocked_text`.
    6. `blocked` never speaks of a running job: that a write or a sync runs is the window's one fact for every button.
    7. `command` is a line that runs as printed, except `add_bought_file`'s, where `PATH` stands for the file.
    8. `tip_text` says what the button does, as its tooltip, and is null when the label says it; it is never why the
       button is blocked."""
    id: Annotated[ActionId, F("The catalogue method the button calls.", shown=False)]
    label: Annotated[str, F("The button's words.")]
    tip_text: Annotated[str | None, F("What the button does, as its tooltip, or null when the label says it.")]
    primary: Annotated[bool, F("Whether it is the list's main button.")]
    blocked: Annotated[bool, F("Whether it cannot be pressed now; `blocked_text` says why.")]
    blocked_text: Annotated[str | None, F("Why it cannot be pressed, or null when it can.")]
    command: Annotated[str, F("The command line a person types for the same thing (from the catalogue).")]


@shape
class Confirm(TypedDict):
    """What a confirmation says before an act that needs one."""
    title: Annotated[str, F("The question.")]
    body: Annotated[str, F("What it means, in words.")]
    confirm_label: Annotated[str, F("The words of the button that goes ahead.")]
    tone: Annotated[Tone, F("How the confirm button looks (`danger` for something that destroys, else `primary`).")]


@shape
class StatusLine(TypedDict):
    """A status mark and its words: one line of a card's state."""
    tone: Annotated[MarkTone, F("The mark's colour.")]
    text: Annotated[str, F("The words next to it.")]


@shape
class ByQuality(TypedDict):
    """A count for each quality class."""
    lossless: Annotated[int, F("Songs that are lossless.")]
    good_lossy: Annotated[int, F("Songs that are lossy but good.")]
    weak: Annotated[int, F("Songs whose cutoff is 17 kHz or less.")]
    fake: Annotated[int, F("Songs that claim to be lossless and are not.")]
    missing: Annotated[int, F("Songs with no file found.")]


@shape
class TrackRow(TypedDict):
    """One song as a list shows it: a Library row, a to-do item, a change move (to-do items add `group` and `detail`,
    moves add `from`, `to`, `to_not_lossless`)."""
    track_id: Annotated[str, F("The song's id.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    folder: Annotated[str, F("The playlist folder the file is in; empty for the user's own songs from the import, "
                             "which belong to no playlist folder.")]
    duration_s: Annotated[float, F("The length in seconds.")]
    status: Annotated[Status, F("What the sound check made of the file.")]
    quality: Annotated[Quality, F("The colour class: lossless green, good_lossy yellow, weak red, fake purple, "
                                  "missing red.")]
    quality_label: Annotated[str, F("The words next to the colour: LOSSLESS, 20.0 kHz, LOSSY, FAKE · 16.0 kHz, "
                                    "NOT FOUND.")]
    cutoff_hz: Annotated[int | None, F("The measured cutoff in Hz, if measured; `quality_label` is its words.",
                                       shown=False)]
    source: Annotated[Source | None, F("Where the file came from, or null.")]
    source_name: Annotated[str | None, F("The source in short words: Qobuz, YT Music, SoundCloud, YouTube, bought; "
                                         "`own file` for a file the import found.")]
    in_playlists: Annotated[bool, F("Whether a playlist still holds the song.")]
    own: Annotated[bool, F("A file of the user's own that the import found (no playlist holds it): the table never "
                           "dims it. False for a downloaded or bought one.")]
    hidden: Annotated[bool, F("Whether the user hid the song.")]
    upgrade_ready: Annotated[bool, F("Whether a better version is waiting.")]
    path: Annotated[str | None, F("The file's path (absolute for the user's own songs), or null when there is none.")]
    added: Annotated[str | None, F("The playlist day (an ISO time); for an own file the day Discjockey first saw it.")]
    cover_url: Annotated[str | None, F("The media URL of the embedded cover, else the Spotify image URL, else null "
                                       "(show a placeholder).", shown=False)]
    rev: Annotated[str | None, F("The record's revision (10 hex): send it back as `expect` / `--if-rev` so the write "
                                 "refuses if the song changed since this read.", shown=False)]


@shape
class WaitMark(TypedDict):
    """What a song without a file waits for, on its Library row and its details: the red NOT FOUND, or a quiet Waiting or
    Switched off."""
    tone: Annotated[Literal["missing", "quiet"], F("`missing`: a red badge (nothing usable was found); `quiet`: a "
                                                  "muted word.")]
    text: Annotated[str, F("\"NOT FOUND\", \"Waiting\" or \"Switched off\".")]
    tip_text: Annotated[str, F("Its tooltip.")]


@shape
class AwayMark(TypedDict):
    """Why a row's file isn't there to play, said in place of its quality badge (a Library row, a To-do item)."""
    text: Annotated[str, F("\"Offline\", \"Folder not found\" or \"Missing\".")]
    tip_text: Annotated[str, F("The panel's whole line, as its tooltip: \"Offline: connect the drive\".")]


@shape
class ResultCounts(TypedDict):
    """How many of a running job's results so far fall under each filter of its live list (`ActionFinished.counts`,
    `views.add_result`). It counts results as they come, one for each action of the run (the Auto-upgrade at a run's end
    sends none). `RunCounts` counts the filed report: its `problems` also what no action made (what the read of the
    playlists found), and a better version found is under neither its `lossless` nor its `lossy`. So for one run the two
    can differ: don't show both under the same words."""
    all: Annotated[int, F("Every result.")]
    lossless: Annotated[int, F("Results whose file is lossless.")]
    lossy: Annotated[int, F("Results whose file is lossy, a fake lossless one included.")]
    problems: Annotated[int, F("Results that need the user.")]


@shape
class ResultBadge(TypedDict):
    """A finished song's badge, the few words beside it and which file's picture is its own (`views.result_badge`): what
    a finished song's card and a run's row say."""
    tone: Annotated[Literal["lossless", "good_lossy", "weak", "fake", "missing", "other", "muted"], F(
        "The badge's colour: a quality's, `other` for a moved file, `muted` for any other line without a quality.",
        shown=False)]
    quality: Annotated[Quality | None, F("The quality the badge speaks of, or null when it speaks of none (moved, "
                                         "dropped, …).", shown=False)]
    text: Annotated[str, F("The badge's words (\"LOSSLESS\", \"FAKE · 16.0 kHz\", \"UPGRADE READY\").")]
    row_text: Annotated[str, F("The badge in a list of songs: `text`, for a lossy file with its source (\"20.0 kHz · "
                               "YT Music\"), for no internet \"NO INTERNET · retried next run\".", shown=False)]
    chip: Annotated[Literal["lossless", "lossy", "problems"] | None, F(
        "The filter of a live list the line falls under, by the quality the badge speaks of (`problems`: a line that "
        "needs the user); null for one that is in \"All\" alone (moved, dropped, …).", shown=False)]
    line_text: Annotated[str | None, F("The few words beside it (\"audibly lossy\"), or null.")]
    picture: Annotated[Which | None, F("Which file's spectrum belongs to the line (`spectrum`'s `which`): the parked "
                                       "version's for a better version found, the song's own for every other line with "
                                       "a file, else null.", shown=False)]


@shape
class Result(TypedDict):
    """One report line (also `ActionFinished.result`, run sections and op results): the payload copy of
    `events.Result`."""
    section: Annotated[str, F("The report section the line belongs to (`report.SECTIONS`). `moved`, `adopted` and "
                                      "`conflicts` are no longer written by new runs; they stay in the list because "
                                      "past runs' reports have them.")]
    folder: Annotated[str, F("The playlist folder.")]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    track_id: Annotated[str | None, F("The song's id, or null.", shown=False)]
    note: Annotated[str, F("What happened, in words.")]
    status: Annotated[Status | None, F("What the sound check made of the file, or null.")]
    source: Annotated[str | None, F("Where the file came from: one of `Source`'s values, or another word the engine "
                                    "reports; null when there is none.")]
    cutoff_hz: Annotated[int | None, F("The measured cutoff in Hz, or null.", shown=False)]
    path: Annotated[str | None, F("The file's path, or null.")]
    error_kind: Annotated[ErrorKind | None, F("For an error line: what kind; null elsewhere.")]
    found_status: NotRequired[Annotated[Status | None, F(
        "upgrade_ready: the found file's status (`status` stays the current file's; a SoundCloud original can be "
        "lossless). Missing in runs saved before it.")]]
    cover_url: NotRequired[Annotated[str | None, F("`run(run_id)` only: the cover of rows shown one by one.",
                                                   shown=False)]]
    badge: NotRequired[Annotated[ResultBadge, F("`run(run_id)` only: the badge of the rows shown one by one. Made when "
                                                "the run is read, never stored in its report.")]]


@shape
class ProblemAction(TypedDict):
    """The one way on from a problem."""
    label: Annotated[str, F("The button's words.")]
    goto: Annotated[ProblemGoto, F("Where it leads; the window maps it to an address or to its own Retry / Open "
                                   "report.", shown=False)]


@shape
class ProblemWords(TypedDict):
    """A problem as a page says it (`words.problem_words`)."""
    title_text: Annotated[str, F("The headline.")]
    detail_text: Annotated[str | None, F("The message without a repeat of the headline; null when the headline (or "
                                         "the button) says it all.")]
    action: Annotated[ProblemAction | None, F("The way on, or null when there is none.")]


@shape
class FailNext(TypedDict):
    """One command that moves on after a problem."""
    run: Annotated[str, F("The command line to run.")]
    why: Annotated[str, F("What it is for.")]


@shape
class FailPersonStep(TypedDict):
    """One step only a person can do."""
    id: Annotated[str, F("The step's id (`step:relocate_new`, `step:reload_tag`, ...).", shown=False)]
    say: Annotated[str, F("What the person does, in words.")]
    then: Annotated[str | None, F("The command that goes on afterwards, or null.")]


@shape
class Fail(TypedDict):
    """A problem answer: `{ok: false, kind, message}`, the window's words for it (`said`) and, from the bridge
    decorator, the command line's view of it (issue 39, `discjockey/hub/outcomes.py`); the window ignores the latter.
    `said` (but on a `bad_args`), `outcome`, `reason`, `next`, `person_steps` and `data` are always present on an
    answer of the engine, optional here so a failure the window makes itself needs no command line fields. A `bad_args`
    is a `CliFail` without `said`; the window never sends what makes one, except `edit_favourites` with a place that
    went away since the sidebar was read."""
    ok: Annotated[Literal[False], F("Always false on a problem.", shown=False)]
    kind: Annotated[ProblemKind, F("Why it failed; the window reads this.")]
    message: Annotated[str, F("Plain words for the person.")]
    said: NotRequired[Annotated[ProblemWords, F(
        "The problem as a page says it; on every answer of the engine but `bad_args`. A command prints `message`.")]]
    service: NotRequired[Annotated[PlaylistService, F(
        "Set when a playlist service caused the problem (a SourceError); absent for every other.")]]
    setting: NotRequired[Annotated[SettingKey, F(
        "Only with kind `setting_off` (add_playlist for a link that needs a Settings choice that is off).")]]
    outcome: NotRequired[Annotated[FailOutcome, F("The command line's outcome of the problem.", shown=False)]]
    reason: NotRequired[Annotated[str, F("The closed reason of the problem (`outcomes.REASONS`).", shown=False)]]
    next: NotRequired[Annotated[list[FailNext], F("The commands that move on.")]]
    person_steps: NotRequired[Annotated[list[FailPersonStep], F("The steps only a person can do.")]]
    data: NotRequired[Annotated[dict[str, Any] | None, F(
        "Facts that belong to the reason, a different object per reason (`outcomes.REASONS`); null or absent when "
        "there are none.")]]


@shape
class CliFail(Fail):
    """A failed answer as any caller can get it: a `Fail` whose `kind` can also be `bad_args` (a typed id or word that
    names nothing: `BadId`, an unknown `--plan`). Every failure the engine answers is checked against this shape."""
    kind: Annotated[FailKind, F("Why it failed; `bad_args` as `FailKind` says.")]


@shape
class Empty(TypedDict):
    """An answer or a job result with nothing in it (`{}`)."""


@shape
class Freshness(TypedDict):
    """How fresh the answers are, from the stored records alone: never a scan or a fetch."""
    scanned_at: Annotated[str | None, F("When the index was last scanned (a watched folder's last scan), an ISO "
                                        "time; null while there is no music folder, no library.db or nothing was "
                                        "scanned.")]
    read_at: Annotated[str | None, F("When the playlists were last read, an ISO time; null when none was.")]


ANSWERS: dict[str, str] = {"freshness": "Freshness"}
RESULTS: dict[str, str] = {}

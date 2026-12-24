"""The shapes of Setup, Settings, the music folder, the watched folders and the import, tidy-up and the move log, the
reads with network and the AIFF plan (issue 39, phase 2, E7d), and the results of the jobs they start. The meanings are
those of `docs/hub-bridge-contract.md` ("Tidy-up and the move log", "Read with network", "Setup wizard", "Settings",
"The music folder", "Watched folders and the import", "Convert and clean names").

`ANSWERS` maps a method to the shape of its answer without `ok` (a J method: the shape of its job's result); `RESULTS`
maps a job kind to the shape of its `JobFinished.result`."""
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from .common import (Action, CardTone, Confirm, Empty, FailNext, MarkTone, Outcome, PlaylistLine, PlaylistService,
                     Result, StateTone, TextPart, Tone, TrackRow)
from .kernel import F, alias, shape
from .library import Browser, Crate, LibraryView, PlaylistInfo, PlaylistTrack, Service
from .todo import AiffBatchResult, CdjWords, UndoResult


def _extend(base: type, name: str, doc: str, fields: dict):
    """A shape that extends `base` with fields one of which is a Python keyword (`from`): `class X(Base)` cannot spell
    it, so the class is made through `base`'s own metaclass. The generated TypeScript is `Base & { ... }` as for any
    subclass."""
    return shape(type(base)(name, (base,), {"__annotations__": fields, "__module__": __name__, "__doc__": doc}))


def _record(name: str, doc: str, fields: dict):
    """A shape with a field whose name is no Python name (`from`, `yt-dlp`): the functional `TypedDict` form."""
    cls = TypedDict(name, fields)
    cls.__doc__ = doc
    return shape(cls)


# --- the music folder, the app update, the setup status ---

MusicState = alias(
    "MusicState", Literal["ok", "not_chosen", "missing"],
    doc="Where the music folder stands: `ok` (bound), `not_chosen` (Setup's first step) or `missing` (config.json "
        "names a folder that is not there, e.g. an unplugged drive).")
FolderKind = alias(
    "FolderKind", Literal["new", "empty", "discjockey_library", "other_files"],
    doc="What a usable folder holds: `new` (not there yet, made on the user's choice), `empty`, "
        "`discjockey_library` (a Discjockey library already) or `other_files` (the page asks before using it).")
FolderProblem = alias(
    "FolderProblem",
    Literal["not_absolute", "not_a_folder", "system_folder", "inside_app", "is_support_dir", "not_writable"],
    doc="Why a folder can't be the music folder.")
SetupStep = alias(
    "SetupStep", Literal["music", "tools", "spotify", "downloads", "playlists"],
    doc="The required step `setup_status` names next; `downloads` is Qobuz signed in or left out.")
SetupStepId = alias(
    "SetupStepId", Literal["music", "existing", "tools", "spotify", "downloads", "playlists"], const="SETUP_STEPS",
    doc="Setup's six steps, in order: the five required ones (`SetupStep`) and \"Your existing music\", which is never "
        "required.")
SpotifyState = alias(
    "SpotifyState", Literal["connected", "left_out", "not_connected", "not_set_up"],
    doc="Where Spotify stands: `connected` (a login is saved); `left_out` (skipped, and no switched-on playlist line is "
        "Spotify's); `not_connected` (the Client ID is saved, the sign-in is not); `not_set_up` (no Client ID).")


@shape
class MusicStatus(TypedDict):
    """The music folder (spec public-release §4)."""
    state: Annotated[MusicState, F("Where the folder stands.")]
    path: Annotated[str | None, F("The bound or missing folder; null while none is chosen.")]
    path_text: Annotated[str | None, F("`path` as the page says it (words.short_path): `~` for the home folder, "
                                       "`~/Music/X` under it, any other path whole; null while `path` is null.")]
    suggested: Annotated[str, F("The default to offer (`~/Music/Discjockey`).")]
    suggested_text: Annotated[str, F("`suggested` as the page says it (words.short_path): the first screen shows it before "
                                     "any folder is checked.")]
    ready: Annotated[bool, F("The folder is chosen and there (`state` is `ok`): Setup's music step is done, the page "
                             "shows the folder instead of the chooser.")]


@shape
class FolderCheck(TypedDict):
    """What `check_music_folder(path)` found; it changes nothing."""
    path: Annotated[str, F("The resolved folder.")]
    path_text: Annotated[str, F("`path` as the page says it (words.short_path): `~` for the home folder, `~/Music/X` "
                                "under it, any other path whole.")]
    exists: Annotated[bool, F("Whether the folder is there.")]
    usable: Annotated[bool, F("Whether it can be the music folder; false: `problem` names why.")]
    problem: Annotated[FolderProblem | None, F("Why it is not usable, else null.")]
    kind: Annotated[FolderKind | None, F("What a usable folder holds; null when it is not usable.")]
    message: Annotated[str | None, F("The refusal in plain words; given whenever `usable` is false, null when usable.")]
    line_text: Annotated[str, F("The one line under the checked folder, in the engine's words: what a usable folder holds "
                                "(`kind`), or `message` when it cannot be used. `setup music --dry-run` prints it as the "
                                "page's headline.", headline=True)]
    line_tone: Annotated[MarkTone, F("The mark of that line: `good` (new, empty or a Discjockey library), `warn` (other "
                                     "files are in it), `problem` (cannot be used).")]
    needs_yes: Annotated[bool, F("Setting it needs a yes: a usable folder with other files in it (`kind` `other_files`), "
                                 "or this process has another music folder open (setting it closes the window). A "
                                 "command line process has no folder open: there it is the other-files case only.")]
    confirm: Annotated[Confirm | None, F("The question to ask when `needs_yes`, as the window asks it: closing the "
                                          "window (led by the other-files sentence when both hold) or the other files "
                                          "alone; null otherwise. `setup music`'s own question on the command line is "
                                          "a different, fixed one.")]


@shape
class MusicFolderAnswer(TypedDict):
    """The answer of `retry_music_folder`: the status after the try."""
    music: Annotated[MusicStatus, F("Where the music folder stands now.")]


@shape
class MusicFolderSet(TypedDict):
    """The answer of `set_music_folder(path)`: it answers at once, no job."""
    music: Annotated[MusicStatus, F("Where the music folder stands now: with `restart`, the folder just saved (the open "
                                    "window keeps its library until reopened).")]
    restart: Annotated[bool, F("True when the choice is saved but the open window keeps its library: ask to reopen, "
                               "then `quit()`.")]


@shape
class AppUpdate(TypedDict):
    """`app_update(check)`: the update check's last answer (the event `AppUpdate` carries its first four fields and the three texts); without
    `check` it never touches the network."""
    state: Annotated[Literal["available", "up_to_date", "unknown"], F(
        "`unknown`: no answer yet (offline, rate limit, or a version that is not plain); the page shows nothing.")]
    current: Annotated[str, F("This app's version.")]
    latest: Annotated[str | None, F("The newest version; only for `available`.")]
    url: Annotated[str | None, F("The release page; only for `available`.", shown=False)]
    ran_check: Annotated[bool, F("This call ran the update check (`--check`); the network is asked only when the last "
                                 "answer is a day old.")]
    checked_at: Annotated[str | None, F("When the last answer was fetched; null when it never was.")]
    message: Annotated[str | None, F("Why a check that ran has no answer (a developer's version asks nobody; GitHub could "
                                     "not be reached); null otherwise.")]
    about_text: Annotated[str | None, F("The About row's state after the version (words.update_about): \"up to date\", "
                                        "\"1.8 is available\", or null without an answer.")]
    link_text: Annotated[str | None, F("The link's words (words.update_link): \"Discjockey 1.8 is available\" while "
                                       "`available` with `latest` and `url`, else null.")]
    panel_text: Annotated[str | None, F("The About panel's word for an app that is the newest (words.update_panel): "
                                        "\"Up to date\" while `up_to_date`, else null.")]


@shape
class LastCheck(TypedDict):
    """A saved login check (settings.json): when it ran and what it found."""
    ok: Annotated[bool, F("Whether the login worked.")]
    problem: Annotated[str | None, F("What was wrong, else null.")]
    kbps: Annotated[int | None, F("The stream quality found, else null.")]
    at: Annotated[str, F("When the check ran, an ISO time.")]


@shape
class AccountStatus(TypedDict):
    """A YouTube or SoundCloud account that is set up."""
    browser: Annotated[Browser, F("The browser the login is read from.", shown=False)]
    browser_name: Annotated[str, F("The browser's name.")]
    daily_limit: Annotated[int, F("How many downloads a day the account may make.")]
    profile: Annotated[str | None, F("The browser profile's folder; null: the default one, or Safari's only one.",
                                     shown=False)]
    profile_name: Annotated[str | None, F("The profile's display name; null when it can't be read.")]
    last_check: Annotated[LastCheck | None, F("The last login check; null when never checked since it was saved.")]


@shape
class SetupStatusTools(TypedDict):
    """Which tools are found."""
    ffmpeg: Annotated[bool, F("ffmpeg is found.")]
    ffprobe: Annotated[bool, F("ffprobe is found.")]
    deno: Annotated[bool, F("deno is found.")]


@shape
class SetupStatusAccounts(TypedDict):
    """The two accounts of the download logins."""
    youtube: Annotated[AccountStatus | None, F("The YouTube account, or null when none is set up.")]
    soundcloud: Annotated[AccountStatus | None, F("The SoundCloud account, or null when none is set up.")]


@shape
class SetupStatusYoutubeMusic(TypedDict):
    """YouTube Music's Liked music."""
    liked_music: Annotated[bool, F("Settings' \"Read my Liked music\" is on (it only counts with a YouTube account: "
                                   "forgetting that login turns it off for good).")]
    can_turn_on: Annotated[bool, F("A YouTube account is set up.")]
    listed: Annotated[bool, F("A Liked music line is in playlists.txt, switched on or off.")]
    on: Annotated[bool, F("The Liked music switch as shown: `liked_music` and `can_turn_on`.")]
    can_add: Annotated[bool, F("\"Add Liked music to my playlists\" is offered: the choice is on and no Liked music line "
                               "is listed yet.")]
    sub_text: Annotated[str, F("The switch's second line (words.liked_music_sub): what it uses, or why it can't be "
                               "turned on.")]


SettingsRowId = alias(
    "SettingsRowId",
    Literal["qobuz", "youtube", "soundcloud", "spotify", "youtube_music", "music", "folders", "upgrades", "programs",
            "about", "reports"],
    const="SETTINGS_ROWS",
    doc="The Settings list's rows, in order.")


@shape
class SettingsRowLine(TypedDict):
    """One row of the Settings list: its mark, its line and the colour of its panel's card."""
    id: Annotated[SettingsRowId, F("The row.")]
    tone: Annotated[StateTone | None, F("The row's mark; `none` is the dashed ring of something not set up; null: the row "
                                        "has no mark (About, Reports, a running import).")]
    line_text: Annotated[str, F("The one line the row says about its state (words.settings_row_line).")]
    card_tone: Annotated[CardTone, F("The colour of the row's panel card; `default` where the panel has no state card.",
                                     shown=False)]


@shape
class SetupStepRow(TypedDict):
    """One step of Setup: where it stands and what its Continue button does."""
    id: Annotated[SetupStepId, F("The step.")]
    done: Annotated[bool, F("The step is done.")]
    reachable: Annotated[bool, F("The strip can open the step: with no music folder only the first step; then every step "
                                 "up to the first required one not done, and \"Your existing music\" always.")]
    optional: Annotated[bool, F("The step is never required: \"Your existing music\" never blocks Continue and never locks a "
                                "later step.")]
    blocked: Annotated[bool, F("Continue is off on this step; `blocked_text` says why.")]
    blocked_text: Annotated[str | None, F("Why Continue is off (words.setup_step_blocked), null when it is not.")]
    continue_filled: Annotated[bool, F("Continue is the screen's filled button: not blocked and, on an optional step, "
                                       "done (before that its own main action is the filled one).")]
    card_tone: Annotated[CardTone, F(
        "The frame of the step's card: `good` once the thing itself is set up (the music folder is there, an import "
        "folder is watched, Spotify is connected), else `default`: a step still to do is not wrong, so Setup's Spotify "
        "card stays `default` where Settings' is `problem` (words skipped or left out do not count as set up).")]


@shape
class DownloadsViewSpotify(TypedDict):
    """Spotify's state beside the ladder (`login list` shows it; `setup status`' Spotify row says the same)."""
    state: Annotated[SpotifyState, F("Where Spotify stands.")]
    app: Annotated[bool, F("The Spotify Client ID is saved: the panel offers its form while it is, and sends the person to "
                           "Setup to make the Spotify app while it is not.")]
    user: Annotated[str | None, F("The account's name while connected, else null.")]
    text: Annotated[str, F("The sentence for the state (words.SPOTIFY_STATE).")]
    tone: Annotated[StateTone, F("The state's mark: `good` connected, `none` left out, else `problem`.")]
    card_tone: Annotated[CardTone, F("The panel card's frame: `good` connected, `default` left out, else `problem`.",
                                     shown=False)]
    title_text: Annotated[str, F("The state as the panel's headline (words.spotify_title).")]
    note_text: Annotated[str, F("The line under the headline (words.spotify_note): what Spotify is for, or, left out, how "
                                "to bring it back.")]
    row_text: Annotated[str, F("The state as Settings' row says it (words.spotify_row).")]


@shape
class SetupStatus(TypedDict):
    """What is set up (`setup_status()`): open the wizard while `complete` is false. It never carries a secret, only
    whether it is there. Setup's \"Your existing music\" step is not among the required ones: `existing` never changes
    `next_step` or `complete` and never blocks Continue."""
    music: Annotated[MusicStatus, F("The music folder; unbound, `playlists` and `complete` are false.")]
    tools: Annotated[SetupStatusTools, F("Which tools are found.")]
    spotify_app: Annotated[bool, F("The Spotify Client ID is saved.")]
    spotify_login: Annotated[bool, F("The Spotify login is there.")]
    qobuz: Annotated[bool, F("The Qobuz login is saved (stays false when Qobuz was left out).")]
    playlists: Annotated[bool, F("playlists.txt has playlists.")]
    complete: Annotated[bool, F("Every required step is done.")]
    next_step: Annotated[SetupStep | None, F("The first required step not done, null when none.")]
    version: Annotated[str, F("`discjockey.__version__` (Settings → About shows it).")]
    qobuz_skipped: Annotated[bool, F("\"I don't have Qobuz\": the Downloads step counts as done.")]
    spotify_skipped: Annotated[bool, F("\"I don't use Spotify\": the choice itself (connecting Spotify clears it). The "
                                       "step counts as done only while `spotify.state` is `left_out`: a switched-on "
                                       "Spotify playlist needs the login, so it stays to do.")]
    youtube_music: Annotated[SetupStatusYoutubeMusic, F("YouTube Music's Liked music.")]
    auto_upgrade: Annotated[bool, F("\"Upgrade automatically when I sync\" (Settings, Setup's Downloads step): on by "
                                    "default; false too when settings.json can't be read.")]
    existing: Annotated[bool, F("Setup's \"Your existing music\" step is done: an import folder is watched or it was "
                                "skipped.")]
    import_folders: Annotated[int, F("The import folders watched.")]
    import_skipped: Annotated[bool, F("Skip was pressed on \"Your existing music\" (`setup_skip_import`).")]
    qobuz_last_check: Annotated[LastCheck | None, F("The saved Qobuz login check, null when none.")]
    spotify_user: Annotated[str | None, F("The Spotify account's display name saved at login; null when not "
                                          "connected or not known.")]
    accounts: Annotated[SetupStatusAccounts, F("The YouTube and SoundCloud accounts.")]
    rows: Annotated[list[SettingsRowLine], F(
        "The Settings list's rows in order, each with its mark and line. `folders` is not among them: its line counts a "
        "running import live (`watched_folders`).")]
    attention: Annotated[SettingsRowId, F("The row `#/settings` opens: the first row (not `folders`) whose mark is "
                                          "`problem` or `warn`, else `qobuz`.")]
    steps: Annotated[list[SetupStepRow], F("Setup's six steps in `SETUP_STEPS` order, each with where it stands. "
                                           "`next_step` and `complete` stay the five required ones.")]
    spotify_tone: Annotated[StateTone, F(
        "The mark of Setup's Spotify line (`views.setup_spotify_card`): `good` once connected, else `none`: a step still to "
        "do is not a problem in Setup, where Settings' mark (`spotify.tone`) is `problem`.")]
    spotify_can_skip: Annotated[bool, F(
        "\"I don't use Spotify\" is offered: Spotify is not connected and was not left out already.")]
    spotify_parts: Annotated[list[TextPart], F("Setup's Spotify line (words.setup_spotify_parts): the state in words, its "
                                               "first words strong where the line leads with them.")]
    spotify: Annotated[DownloadsViewSpotify, F(
        "Spotify's state with its words, marks and buttons' facts, from the same read as `spotify_app`, `spotify_login` "
        "and `spotify_user`: the Spotify panel of Settings reads it all from here (`downloads_view` says the same).")]
    reports_text: Annotated[str, F("The Reports panel's headline (words.reports_text): \"No reports yet\", \"1 sync "
                                   "report\", \"1,240 sync reports\".")]


@shape
class RekordboxStatus(TypedDict):
    """rekordbox on this Mac now: its library's state and whether it runs; the window's pair."""
    state: Annotated[Literal["ready", "none", "unreadable"], F("What rekordbox's library is like.")]
    running: Annotated[bool, F("Whether rekordbox runs.")]


@shape
class RekordboxStatusAnswer(RekordboxStatus):
    """What `rekordbox_status()` answers: the window's pair plus the command line's richer answer (the window reads
    `state` and `running` only). It works without a music folder and answers from a cache while a writer holds
    `rekordbox.lock`."""
    state_text: Annotated[str, F("The state in words.", headline=True)]
    problem: Annotated[Literal["unclean", "busy", "key", "db_version", "schema"] | None,
                       F("What is wrong with the library, else null.")]
    problem_text: Annotated[str | None, F("The problem in words, else null.")]
    version: Annotated[str | None, F("rekordbox's version, null where unknown.")]
    library: Annotated[str | None, F("master.db's path, null where unknown.", shown=False)]
    db_version: Annotated[str | None, F("master.db's DB version, null where unknown.")]
    modified_at: Annotated[str | None, F("master.db's modified time (local ISO, to the second), null where unknown.")]
    size: Annotated[int | None, F("master.db's size in bytes, null where unknown.")]
    writing: NotRequired[Annotated[bool, F("Present (true) while a Discjockey writer holds `rekordbox.lock`: `state` "
                                           "is then the last value read.")]]
    as_of: NotRequired[Annotated[str | None, F("With `writing`: when that value was read (an ISO time), null when "
                                                "none was read yet.")]]


# --- logins, the download sources, the tools ---

@shape
class LoginBrowserProfile(TypedDict):
    """One browser profile and whether it holds a login."""
    id: Annotated[str | None, F("The profile's folder; null is Safari's only profile.", shown=False)]
    name: Annotated[str, F("The profile's display name.")]
    signed_in: Annotated[bool, F("Whether the profile holds a login of the service.")]


@shape
class LoginBrowser(TypedDict):
    """An installed browser."""
    id: Annotated[Browser, F("The browser.", shown=False)]
    name: Annotated[str, F("Its name.")]
    default: Annotated[bool, F("The Mac's default browser.")]
    readable: Annotated[bool, F("Whether its login files can be read.")]
    problem: Annotated[Literal["no_access", "locked"] | None, F(
        "Why it can't be read: `no_access` (Safari without Full Disk Access) or `locked`; else null.")]
    profiles: Annotated[list[LoginBrowserProfile], F("Its profiles and which hold a login.")]


OfferKind = alias(
    "OfferKind", Literal["found", "none", "unreadable"],
    doc="What the account panel offers first: `found` (a profile holds a login), `none` (no login in the browsers "
        "looked in), `unreadable` (macOS keeps the browser's logins shut).")


@shape
class LoginOffer(TypedDict):
    """The login an account panel offers, with its words."""
    kind: Annotated[OfferKind, F("`found`, `none` (no login in `searched`; `browser` is null when no browser on this "
                                 "Mac can be read) or `unreadable`.", shown=False)]
    browser: Annotated[Browser | None, F("The browser offered; null when no browser on this Mac can be read.", shown=False)]
    browser_name: Annotated[str | None, F("The browser's name, null with `browser`.")]
    profile: Annotated[str | None, F("The profile's folder; null: the default one.", shown=False)]
    profile_name: Annotated[str | None, F("The profile's display name; only when the browser has more than one.")]
    searched: Annotated[list[str], F("The browsers looked in (a `none` offer); one name for a browser picked by hand.")]
    text: Annotated[str, F("The sentence: \"Found your YouTube login in Chrome (DJ).\", \"No YouTube login in Chrome, "
                           "Firefox or Safari.\" or what macOS refused.")]
    hint_text: Annotated[str | None, F("The quieter line: what Use it does (`found`: it checks one song), what Sign in "
                                       "does (`none`), what to do about a shut login (`unreadable`); null for a `none` "
                                       "offer without a browser name.")]
    needs_full_disk_access: Annotated[bool, F("macOS keeps Safari's logins shut (`unreadable`, Safari): only the "
                                              "person can give Discjockey Full Disk Access, so the panel's button "
                                              "opens System Settings.", shown=False)]


@shape
class LoginChoice(TypedDict):
    """One row of the \"Use another browser\" menu: a browser and one of its profiles."""
    key: Annotated[str, F("`<browser>:<profile id or #index>`, unique in the menu.", shown=False)]
    label: Annotated[str, F("The browser, with the profile's name when it has several.")]
    note_text: Annotated[str | None, F("The mark: `needs Full Disk Access`, `signed in`, `default browser`; else null.")]
    good: Annotated[bool, F("The row holds a login.")]
    browser: Annotated[Browser, F("The browser.", shown=False)]
    browser_name: Annotated[str, F("Its name.")]
    profile: Annotated[str | None, F("The profile's folder; null: the default one.", shown=False)]
    profile_name: Annotated[str | None, F("The profile's display name; only when the browser has several.")]
    signed_in: Annotated[bool, F("The profile holds a login (never for a browser macOS keeps shut).")]
    no_access: Annotated[bool, F("macOS keeps this browser's logins shut.")]
    offer: Annotated[LoginOffer, F("What the panel offers when this row is picked.")]


@shape
class FindLogins(TypedDict):
    """`find_logins(service)`: the installed browsers, the default first, and which profiles hold a login."""
    browsers: Annotated[list[LoginBrowser], F("The installed browsers, the default one first.")]
    offer: Annotated[LoginOffer, F("The login offered first: the first signed-in profile of a readable browser (default "
                                   "first, then by name); else the browsers looked in; all shut: the first.")]
    menu: Annotated[list[LoginChoice], F("The browser menu: every browser and profile, the default browser first.")]


RungId = alias(
    "RungId", Literal["qobuz", "own", "premium", "free"], const="RUNG_IDS",
    doc="The source ladder's rungs, best first: Qobuz, the artist's own file, Premium streams (YouTube Premium or "
        "SoundCloud Go+), free streams. The window keeps their fixed names, badges and colours by this id.")
HrefKind = alias(
    "HrefKind", Literal["limits"],
    doc="Where a state links to: `limits` (Download limits explains a pause or a used-up day and can lift it; the "
        "window builds `#/limits/<service>` from it).")

# the state of a YouTube or SoundCloud account, as `DownloadsAccount.state` and the ladder's chips say it
_ACCOUNT_STATE = Literal["on", "off", "no_premium", "unreadable", "paused", "used_up"]


@shape
class LadderChip(TypedDict):
    """An account's chip on the ladder's Premium rung."""
    service: Annotated[Literal["youtube", "soundcloud"], F("Which account.")]
    state: Annotated[_ACCOUNT_STATE, F(
        "The account's state as downloads see it: `off` for a login that is no download account "
        "(`DownloadsAccount.download_account` false), whatever its login says.", shown=False)]
    tone: Annotated[StateTone, F("The chip's mark: `good` (signed in), `warn` (no Premium confirmed, paused, used up), "
                                 "`none` (nothing).")]
    label_text: Annotated[str, F("The chip's state in words, for screen readers and its tooltip.")]
    href_kind: Annotated[HrefKind | None, F("`limits` while the account is paused or used up, else null.", shown=False)]


@shape
class LadderRung(TypedDict):
    """One rung of the source ladder."""
    rung: Annotated[RungId, F("Which rung.", shown=False)]
    lit: Annotated[bool, F("The rung is there: Qobuz signed in (also paused or used up: it comes back by itself); the "
                           "artist's own file and free streams always; Premium streams when a download account works.")]
    text: Annotated[str, F("The line under the rung's name in the full ladder.")]
    compact_text: Annotated[str, F("The same line in the compact ladder.")]
    chips: Annotated[list[LadderChip], F("The two account chips on the Premium rung, none on the others.")]


@shape
class DownloadsViewQobuz(TypedDict):
    """The Qobuz rung of the ladder and its panel."""
    state: Annotated[Literal["on", "off", "skipped", "paused", "used_up"], F(
        "`on`; `off` (not signed in, or its last login check failed); `skipped` (\"I don't have Qobuz\"); `paused` "
        "(stopped itself today); `used_up` (today's allowance used).")]
    last_check: Annotated[LastCheck | None, F("The last login check; null when never checked since it was saved.")]
    tracks: Annotated[int, F("Live tracks from Qobuz.")]
    name: Annotated[str, F("The source's name.")]
    tone: Annotated[StateTone, F("The state's mark.")]
    card_tone: Annotated[CardTone, F("The panel card's frame: the state's `tone`, `default` for `none`.", shown=False)]
    works: Annotated[bool, F("The source downloads now or comes back by itself (`on`, `paused`, `used_up`).")]
    href_kind: Annotated[HrefKind | None, F("`limits` while paused or used up, else null.", shown=False)]
    row_text: Annotated[str, F("The state as Settings' row says it; \"not set up · <what it gives>\" while not set up.")]
    compact_text: Annotated[str, F("The state as Setup's compact card head says it; what the login gives while not "
                                   "set up.")]
    title_text: Annotated[str, F("The state as the panel's headline.")]
    sub_text: Annotated[str | None, F("The quieter line under the panel's headline; null without one.")]
    gain_text: Annotated[str | None, F("\"N of your tracks came from Qobuz.\"; null at zero.")]
    share: Annotated[float | None, F("Qobuz's tracks over all the library's live tracks, at most 1; null while the "
                                     "library is empty.")]
    share_text: Annotated[str, F("The stat card's label: \"lossless from Qobuz · of N\", or \"lossless from Qobuz · "
                                 "16-bit AIFF\" while the library is empty.")]


@shape
class DownloadsAccount(TypedDict):
    """A YouTube or SoundCloud rung of the ladder and its account panel."""
    state: Annotated[_ACCOUNT_STATE, F(
        "`on`; `off` (not set up, or its last check found no login / failed); `no_premium` (YouTube: a free login, "
        "used only for Liked music); `unreadable` (macOS did not let Discjockey read the browser's login); `paused`; "
        "`used_up`.")]
    browser: Annotated[Browser | None, F("The browser the login is read from, null when not set up.", shown=False)]
    browser_name: Annotated[str | None, F("The browser's name, null when not set up.")]
    profile: Annotated[str | None, F("The browser profile's folder; null: the default one.", shown=False)]
    profile_name: Annotated[str | None, F("The profile's display name; null when it can't be read.")]
    last_check: Annotated[LastCheck | None, F("The last login check; null when never checked since it was saved.")]
    tracks: Annotated[int, F("The library's live lossy tracks this account brought in at about 256 kbps.")]
    name: Annotated[str, F("The source's name.")]
    tone: Annotated[StateTone, F("The state's mark.")]
    card_tone: Annotated[CardTone, F("The panel card's frame: the state's `tone`, `default` for `none`.", shown=False)]
    works: Annotated[bool, F("The source downloads now or comes back by itself (`on`, `paused`, `used_up`).")]
    href_kind: Annotated[HrefKind | None, F("`limits` while paused or used up, else null.", shown=False)]
    row_text: Annotated[str, F("The state as Settings' row says it; \"not set up · <what it gives>\" while not set up.")]
    compact_text: Annotated[str, F("The state as Setup's compact card head says it; what the login gives while not "
                                   "set up.")]
    title_text: Annotated[str, F("The state as the panel's headline.")]
    sub_text: Annotated[str | None, F("The quieter line under the panel's headline; null without one.")]
    gain_text: Annotated[str | None, F("\"N of your tracks came from free streams at about 130 kbps.\"; null at "
                                       "zero.")]
    download_account: Annotated[bool, F(
        "Downloads go through this login (`Settings.download_accounts`): false for a YouTube login kept only to read "
        "Liked music. The ladder lights its Premium rung from this.", shown=False)]
    gain_caption_text: Annotated[str, F("What the account lifts a stream's quality from (\"with Premium · about 130 "
                                        "without\").")]
    plan_text: Annotated[str, F("The plan's name: \"Premium\" (YouTube) or \"Go+\" (SoundCloud).")]
    gain_with_kbps: Annotated[int, F("The stream quality through the account, in kbps (256).")]
    gain_without_kbps: Annotated[int, F("The free stream's quality, in kbps (130).")]
    gain_without_share: Annotated[int, F("The free stream's bar against the account's full one, in whole percent (51).",
                                         shown=False)]
    sign_out_confirm: Annotated[Confirm, F("The question before Sign out forgets the login.")]
    unreadable: Annotated[LoginOffer | None, F("What the panel offers while `state` is `unreadable` (macOS keeps the "
                                               "browser's login shut), else null.")]


@shape
class DownloadsViewLibrary(TypedDict):
    """The library's live tracks (in a playlist, not hidden) counted by rung."""
    lossless: Annotated[int, F("Lossless tracks (an artist's lossless original counts here).")]
    account: Annotated[int, F("Lossy stream downloads at 200 kbps or more.")]
    free: Annotated[int, F("The lower or unknown ones.")]
    total: Annotated[int, F("Lossless, account and free tracks together.")]


@shape
class DownloadsView(TypedDict):
    """The source ladder and the account panels of Settings and Setup (spec settings-setup §6.4): each download
    source's state and words, the ladder and the library counted by rung. Without a music folder the library counts
    are zero."""
    qobuz: Annotated[DownloadsViewQobuz, F("The Qobuz rung.")]
    youtube: Annotated[DownloadsAccount, F("The YouTube account.")]
    soundcloud: Annotated[DownloadsAccount, F("The SoundCloud account.")]
    library: Annotated[DownloadsViewLibrary, F("The library counted by rung.")]
    ladder: Annotated[list[LadderRung], F("The four rungs, best first (`RungId` order).")]
    ladder_text: Annotated[str, F("The one line under the ladder: what this setup means.")]
    keychain_text: Annotated[dict[str, str], F(
        "The warning macOS's question comes with, by Chromium browser (`chrome`, `brave`, `edge`): \"macOS will ask "
        "about “Chrome Safe Storage” once. Click Always Allow.\" Only a browser macOS has not asked about yet has an "
        "entry: it asks at the first check of a saved login read from that browser, so a saved login with a check "
        "there takes its entry away. Safari and Firefox never have one.")]


@shape
class DownloadsViewAnswer(TypedDict):
    """The answer of `downloads_view()`."""
    downloads: Annotated[DownloadsView, F("The ladder and the panels.")]
    spotify: Annotated[DownloadsViewSpotify, F("Spotify, which is no rung of the ladder: playlists only, never audio.")]


@shape
class AccountCheck(TypedDict):
    """A YouTube or SoundCloud login checked again. Qobuz's check answers nothing of its own: its tone is the Qobuz
    state's (`downloads_view().downloads.qobuz.tone`) and a failure is the answer's problem."""
    ok: Annotated[bool, F("Whether the login is usable.")]
    problem: Annotated[Literal["cookies_unreadable", "not_logged_in", "no_premium", "failed"] | None,
                       F("What is wrong, else null.")]
    kbps: Annotated[int | None, F("The stream quality found, else null.")]
    message: Annotated[str, F("The sentence to show.")]
    tone: Annotated[Literal["good", "warn", "problem"], F("The mark: `good` when it works, `warn` without Premium or "
                                                          "Go+, else `problem`.")]


@shape
class DownloadTool(TypedDict):
    """One download tool in Settings → This Mac."""
    name: Annotated[Literal["yt-dlp", "streamrip"], F("The tool.")]
    version: Annotated[str | None, F("What this window runs; null: not installed.")]
    source: Annotated[Literal["built_in", "updated"], F("`built_in` came with Discjockey, `updated` was brought by "
                                                         "Update download tools.")]
    waiting: Annotated[str | None, F("The version the next start uses, when it differs: an update or a step back "
                                     "waits for a reopen.")]
    previous: Annotated[str | None, F("What Go back would use; null: nothing to go back to.")]
    value_text: Annotated[str, F("The tool as the Programs card says it: \"2025.10.22 (updated)\", \"(built in)\" or "
                                 "\"not installed\" (words.tool_value).")]


@shape
class SetupToolsTools(TypedDict):
    """Which tools are found."""
    ffmpeg: Annotated[bool, F("ffmpeg is found.")]
    ffprobe: Annotated[bool, F("ffprobe is found.")]
    deno: Annotated[bool, F("deno is found.")]


@shape
class ToolRow(TypedDict):
    """One program Discjockey needs from this Mac."""
    name: Annotated[Literal["ffmpeg", "ffprobe", "deno"], F("The program.")]
    found: Annotated[bool, F("The program is found.")]
    tone: Annotated[MarkTone, F("The program's mark: `good` found, `problem` missing (views.tool_rows).")]
    purpose_text: Annotated[str, F("What it does for Discjockey (words.tool_purpose).")]
    line_text: Annotated[str, F("Setup's line for it: `purpose_text`, with \"missing · \" in front while it isn't found "
                                "(words.tool_line).")]
    fix: Annotated[str | None, F("The Terminal line under a missing program, once per command (views.tool_fixes): "
                                 "`brew install ffmpeg` only under ffmpeg while ffmpeg and ffprobe are both missing, "
                                 "under ffprobe when only it is; null when the program is found.")]


@shape
class SetupTools(TypedDict):
    """What `setup_check_tools()` found, and the download tools of Settings → This Mac."""
    tools: Annotated[SetupToolsTools, F("Which tools are found.")]
    programs: Annotated[list[ToolRow], F("The programs in order: ffmpeg, ffprobe, deno.")]
    tone: Annotated[MarkTone, F("The programs' mark as a whole (views.tools_tone): `problem` while any is missing, else "
                                "`good`; Settings' Programs row says the same.")]
    fix_text: Annotated[str | None, F("What to do with the Terminal lines under the missing programs (words.TOOLS_FIX_TEXT): "
                                      "paste them, press Return, check again; null while none is missing.")]
    missing: Annotated[list[str], F("The tools not found.")]
    hints: Annotated[dict[str, str], F("For each missing tool, how to get it.")]
    redirect_uri: Annotated[str, F("The Spotify redirect address to enter in the Spotify app.", shown=False)]
    download_tools: Annotated[list[DownloadTool] | None, F(
        "The download tools in order: `yt-dlp`, then `streamrip` (always `built_in` with null `waiting` and `previous`); "
        "null when reading them failed unexpectedly (`download_tools_problem` says so).")]
    download_tools_problem: Annotated[str | None, F("A plain sentence exactly when `download_tools` is null, else null.")]
    needs_reopen: Annotated[bool, F("A yt-dlp update or step back waits for Discjockey to be opened again "
                                    "(yt-dlp's `waiting` is set).")]
    reopen_title: Annotated[str | None, F("The title of the card that says so (words.REOPEN_TITLE); null while nothing "
                                          "waits.")]
    reopen_text: Annotated[str | None, F("\"Quit Discjockey and open it again to start using yt-dlp X.\"; null while "
                                         "nothing waits (words.reopen_text).")]
    reopen_quit_text: Annotated[str | None, F("The same once Quit was pressed: \"Open Discjockey again to start using "
                                              "yt-dlp X.\"; null while nothing waits.")]
    back_text: Annotated[str | None, F("The Go back link's words (words.tools_back_text): \"Go back to yt-dlp 2025.1\"; "
                                       "null when Go back is not offered (views.tools_back).")]
    back_confirm: Annotated[Confirm | None, F("The question before Go back puts the earlier yt-dlp in place. Null when "
                                              "there is nothing to go back to, and while a yt-dlp waits for a reopen: "
                                              "Go back would only cancel that one, so the person reopens first.")]


@shape
class ToolsChange(TypedDict):
    """The result of `update_tools` and `rollback_tools`: the version the next start uses before and after."""
    before: Annotated[dict[str, str | None], F("The version the next start uses before, per tool.")]
    after: Annotated[dict[str, str | None], F("The version the next start uses after, per tool.")]
    restart: Annotated[bool, F("True when that is not the version this window runs: ask to reopen, then `quit()`.")]
    lines_text: Annotated[list[str], F("The outcome, one line per tool: \"yt-dlp 2025.1 → 2025.2\", or \"yt-dlp 2025.2 "
                                       "(already the newest)\" (words.tools_change_lines).")]


@shape
class AccountSaved(TypedDict):
    """The result of `setup_account` and `account_sign_in`: the login checked and saved (a login without Premium or
    Go+ is saved too)."""
    service: Annotated[Service, F("The service.")]
    browser: Annotated[Browser, F("The browser.", shown=False)]
    profile: Annotated[str | None, F("The profile whose login was found; null: the default one.", shown=False)]
    saved: Annotated[bool, F("Whether the login was saved.")]
    check: Annotated[AccountCheck, F("What the check found.")]
    unreadable: Annotated[LoginOffer | None, F("What the panel offers when Safari's cookies could not be read (Full Disk "
                                               "Access), else null.")]


@shape
class AccountForgotten(TypedDict):
    """The result of `setup_forget_account`."""
    service: Annotated[Service, F("The service whose saved browser was removed.")]


@shape
class SpotifyLogin(TypedDict):
    """The result of `setup_spotify_login`."""
    user: Annotated[str, F("The Spotify account's display name.")]


@shape
class LikedMusicAdded(TypedDict):
    """The result of `add_liked_music`."""
    folder: Annotated[str, F("The folder the Liked music line got (`Liked_music`, or `Liked_music_2`, ... when taken).")]


@shape
class LikedMusicSet(TypedDict):
    """The result of `set_read_liked_music`."""
    read_liked_music: Annotated[bool, F("The choice as saved: the command line says it; the window ignores it.")]


@shape
class AutoUpgradeSet(TypedDict):
    """The result of `set_auto_upgrade`."""
    auto_upgrade: Annotated[bool, F("The value saved (the window ignores it, the command line says it).")]


# --- reads with network ---

@shape
class Candidate(TypedDict):
    """One version of a song a source offers; send it back unchanged to `preview` and `use_candidate`."""
    source: Annotated[str, F("The source (`Source`'s values, or another word the engine reports).")]
    id: Annotated[str, F("The source's id of the version.", shown=False)]
    title: Annotated[str, F("The title.")]
    artist: Annotated[str, F("The artist.")]
    duration_s: Annotated[float | None, F("The length in seconds, else null.")]
    url: Annotated[str | None, F("Where the version is, else null.", shown=False)]
    isrc: Annotated[str | None, F("The ISRC, else null.", shown=False)]
    album: Annotated[str | None, F("The album, else null.")]
    label: Annotated[str | None, F("The label, else null.")]
    image_url: Annotated[str | None, F("The cover's address, else null.", shown=False)]
    key: Annotated[str, F("The version's key.", shown=False)]
    cand_id: Annotated[str, F("The version's id as the command line takes it, `cand:<source>:<id>` (the window "
                              "ignores it).")]
    source_name: Annotated[str, F("The source in short words.")]
    length_diff_s: Annotated[float | None, F("The length against the song's, in seconds (green within 3 s); null when "
                                             "one is unknown.")]
    can_preview: Annotated[bool, F("Whether `preview` can play it (not a Qobuz version).")]
    score: Annotated[float | None, F("How well it matches, 0 to 100; null when not scored.")]
    matches: Annotated[bool, F("Whether it matches the song.")]
    length_ok: Annotated[bool, F("Whether its length is close enough.")]
    current: Annotated[bool, F("The version in the library now (listed first).")]
    rejected: Annotated[bool, F("The user marked it as wrong.")]
    length_tone: Annotated[Literal["good", "warn"] | None, F("The length's colour: `good` when `length_ok`; null when "
                                                             "the length isn't known.")]
    match_tone: Annotated[Literal["good", "warn"] | None, F("The score's colour: `good` when `matches`; null when not "
                                                            "scored.")]
    can_use: Annotated[bool, F("Whether it can be used instead: not the version in the library, not one marked as "
                               "wrong.")]
    no_preview_text: Annotated[str | None, F("Why it can't be played, or null when `preview` can.")]
    line_text: Annotated[str, F("The row's second line: the artist, and what the version is to this song.")]


@shape
class Candidates(TypedDict):
    """`search_candidates(track_id)`: the versions the sources offer, the current one first."""
    track_id: Annotated[str, F("The song's id.", shown=False)]
    track_duration_s: Annotated[float, F("The song's length in seconds.")]
    current_quality_label: Annotated[str, F("The words of the current file's quality.")]
    candidates: Annotated[list[Candidate], F("The versions.")]
    notes: Annotated[list[str], F("Lines about the search.")]


@shape
class PreviewAnswer(TypedDict):
    """`preview(track_id, candidate)`: 30 seconds of a version (youtube_music, soundcloud, youtube only)."""
    url: Annotated[str, F("A media address `<audio>` plays; on the command line (no media server) the file's `file://` "
                          "address.", shown=False)]
    path: Annotated[str, F("The preview's file: 30 seconds as AIFF, for any player.")]


@shape
class AddedPlaylist(TypedDict):
    """`add_playlist(url)`: a pasted link read through its service's reader. Add the row with `link` and
    `suggested_folder`. With the window's draft (`lines`) a playlist it lists already is refused `exists` instead."""
    playlist_id: Annotated[str, F("The playlist's ref (see `playlists()`).", shown=False)]
    service: Annotated[PlaylistService, F("The service.")]
    service_name: Annotated[str, F("The service's name.")]
    link: Annotated[str, F("The link to store.", shown=False)]
    info: Annotated[PlaylistInfo | None, F("What the service says of the playlist, null when not readable.")]
    tracks: Annotated[int | None, F("How many tracks, null when neither the tracks nor the count were read.")]
    readable: Annotated[bool, F("Whether the service shows the playlist.")]
    suggested_folder: Annotated[str, F("The folder name to offer (editable).")]
    hint: Annotated[str | None, F("When not readable: the service's words, the same as `info.hint`; else null.")]
    info_text: Annotated[str, F("The new row's line while it is switched on, as `playlists()` words a row's: its name "
                                "and owner, or the service's hint for a playlist it won't show.")]
    info_tone: Annotated[Tone, F("`problem` when `info_text` is the service's hint, else `muted`.")]
    off_text: Annotated[str, F("What the new row says while the person switches it off: \"switched off · files stay\".")]
    found_text: Annotated[str, F("The found card's line: \"{service} · {owner} · {n} tracks\" (a part not known is "
                                 "left out; `n` is `info.track_count`, else `tracks`).")]
    read_text: Annotated[str, F("What reading it takes: \"Discjockey reads it through your YouTube login\" for Liked "
                                "music, else \"Discjockey can read this playlist\".")]


ChangeKind = alias(
    "ChangeKind", Literal["moves", "rename", "reroute", "add", "switch_off", "unknown", "none"],
    doc="What a playlist edit would do: `moves` or `rename` (files would sit in another folder), `reroute` (only "
        "tracks without a file change folder), `add`, `switch_off` (a playlist is left out of the sync and nothing "
        "else changes), `unknown` or `none`.")


@shape
class ChangePreviewFolder(TypedDict):
    """A folder whose file count a change alters."""
    folder: Annotated[str, F("The folder.")]
    before: Annotated[int, F("Its files before the change.")]
    after: Annotated[int, F("Its files after (0 for a switched-off playlist's folder).")]
    delta: Annotated[int, F("`after` minus `before`.")]
    shown: Annotated[bool, F("Whether the change is one to show: the count changes and no playlist of `lines` that is "
                             "switched off has this folder (a switched-off playlist keeps its files, so its folder "
                             "is no change; the folder of a playlist that is in no line, a removed one, is shown).")]




RenameOffer = _record(
    "RenameOffer",
    "A folder rename on disk a save could do: one per playlist whose folder name changes other than in case and whose "
    "old folder is in `Library/`.",
    {
        "from": Annotated[str, F("The playlist folder's old name.")],
        "to": Annotated[str, F("The new folder name.")],
        "files": Annotated[int, F("How many files are in the folder.")],
        "files_text": Annotated[str, F("`files` as the folder's row says it (words.files_count): \"1 file\", \"1,240 files\".")],
        "offered": Annotated[bool, F("False: show `why_not` instead of the choice.")],
        "why_not": Annotated[str | None, F("Why the rename is not offered (\"A folder called {new} is already in your "
                                           "Library.\"); else null.")],
        "option": Annotated[str, F("The choice's label (\"Rename the folder on disk too\").")],
        "detail": Annotated[str, F("The choice's detail (\"One folder move instead of {n} file moves.\").")],
        "name_text": Annotated[str, F("The folder's row name: \"{from}, the whole folder\" (an undo's folder row says it "
                                      "the same way).")],
    })


# --- the move log and the tidy-up (the ones the tidy preview and the playlist-change preview share) ---

TidyGroup = alias("TidyGroup", Literal["main", "yours", "skipped"],
                  doc="Which group of the tidy list a row is in: `main` (moves by default), `yours` (the person put it "
                      "there) or `skipped` (can't be moved).")


@shape
class TidySkip(TypedDict):
    """Why a file can't be moved."""
    reason: Annotated[Literal["offline", "not_found", "name_taken"], F("The code.")]
    text: Annotated[str, F("The plain words to show (\"Offline, skipped\", \"Not where Discjockey last saw it\", \"A "
                           "file with this name is already in {to}\"); such a row can't be ticked.")]


TidyRow = _extend(TrackRow, "TidyRow", "One file a tidy-up could move: a track row plus where it goes.", {
    "key": Annotated[str, F("The id to name it by: `file:<id>`.")],
    "file_id": Annotated[int, F("The file's id.", shown=False)],
    "from": Annotated[str, F("The folder it is in, relative to `Library/` (`\"\"` is `Library` itself, shown "
                             "\"Library\").")],
    "to": Annotated[str, F("The folder the playlist order puts it in, relative to `Library/`.")],
    "from_text": Annotated[str, F("`from` as the page says it: \"Library\" for `\"\"`, else the folder.")],
    "to_text": Annotated[str, F("`to` as the page says it: \"Library\" for `\"\"`, else the folder.")],
    "from_path": Annotated[str, F("The snapshot path the page sends back to `tidy_up` and `save_playlists`.",
                                  shown=False)],
    "placed_by": Annotated[Literal["app", "user", "import"], F("Who put the file where it is.")],
    "ticked": Annotated[bool, F("Moves by default: no `skip` and placed by the app.")],
    "yours": Annotated[bool, F("Placed by the user or an import: the page marks it \"You put this here\" and lists "
                               "it apart.")],
    "group": Annotated[TidyGroup, F("The group of the list it is in: `skipped` when `skip` is set, else `yours` when "
                                    "`yours`, else `main`.")],
    "skip": Annotated[TidySkip | None, F("Why it can't be moved, else null.")],
    "by_rename": Annotated[str | None, F("Save preview only: the old folder name whose rename on disk would put the "
                                         "file at its target; null in `tidy_preview`.")],
})


@shape
class TidyYours(TypedDict):
    """The \"You put these here\" group of the list, with its one control."""
    count: Annotated[int, F("How many rows are yours.")]
    movable: Annotated[int, F("How many of them can be moved.")]
    mark: Annotated[str, F("The mark on each row (\"You put this here\").")]
    header: Annotated[str, F("The group's header.")]
    control: Annotated[str, F("The control's label (\"Put these in playlist order too\"): it ticks every movable row "
                              "of the group.")]


@shape
class TidyItem(TypedDict):
    """One file of a tidy-up's plan (`tidy_preview` with a selection): what `tidy run --plan` holds a file against."""
    key: Annotated[str, F("`file:<id>`: the id `tidy run` and `--plan` name it by.")]
    file_id: Annotated[int, F("The file's id.", shown=False)]
    from_path: Annotated[str, F("The file's path now.")]
    to: Annotated[str, F("The folder it goes to, relative to `Library/`.")]


@shape
class TidyPlanExtra(TypedDict):
    """What a tidy-up's plan keeps beside its items."""
    way: Annotated[Literal["files", "all", "all_with_yours"], F("Which files the dry run chose, so a run with the plan "
                                                               "chooses them again.", shown=False)]


@shape
class TidyPreview(TypedDict):
    """`tidy_preview()`: every file the playlist order puts somewhere else (\"Tidy up files\")."""
    rows: Annotated[list[TidyRow], F("The files a tidy-up could move; with a selection only the chosen rows.")]
    ticked: Annotated[int, F("How many rows are ticked by default.")]
    tickable: Annotated[int, F("How many of the `rows` can be ticked (those with no `skip`).")]
    count_text: Annotated[str | None, F("\"{n} files move from A to B.\" over the files this answer moves: the rows ticked by "
                                        "default, with a selection the chosen rows that can move; null when none "
                                        "moves.")]
    rekordbox: Annotated[list[str], F("Two lines for the confirmation.")]
    undo_note: Annotated[str, F("\"You can undo this afterwards.\"")]
    empty: Annotated[bool, F("True exactly when `empty_text` is set.")]
    empty_text: Annotated[str | None, F("Null, or the text shown instead of the list (nothing out of place, or only "
                                        "`yours` rows left: the button then stays usable).")]
    yours: Annotated[TidyYours | None, F("The \"You put these here\" group; null when no row is `yours`.")]
    items: NotRequired[Annotated[list[TidyItem], F("With a selection: one per chosen row, the dry run's plan.")]]
    next: NotRequired[Annotated[list[FailNext], F("Without a selection: the dry runs that make a plan, for the files a "
                                                  "tidy-up moves for sure and (when there are some) the ones you put "
                                                  "where they are.")]]
    plan_extra: NotRequired[Annotated[TidyPlanExtra, F("With a selection: what the plan keeps beside its items.",
                                                       shown=False)]]


@shape
class MoveBatch(TypedDict):
    """One batch of moves in the log."""
    id: Annotated[int, F("The batch's id.", shown=False)]
    at: Annotated[str, F("When it started, an ISO time.")]
    when_text: Annotated[str, F("`at` in few words: \"Today 21:47\", \"Yesterday 21:47\", else \"Mon 13 Oct\" (with the year "
                                "when it is not this year's).")]
    title: Annotated[str, F("\"Tidy-up\", \"Saved playlists\", \"Renamed {old} to {new}\" or \"Undo of: {title}\".")]
    moved: Annotated[int, F("The files moved (a folder rename counts the files it carried).")]
    skipped: Annotated[int, F("The moves not made.")]
    undoable: Annotated[int, F("How many moves an undo could still make today; 0: the Undo button reads \"Nothing left "
                               "to undo\".")]
    undone_by: Annotated[int | None, F("The id of the latest undo of it, else null.", shown=False)]
    summary: Annotated[str, F("\"{n} files moved\" / \"1 file moved\", plus \" · {k} not moved\".")]
    undo_text: Annotated[str, F("What the row says beside its time: `summary`, or \"Nothing left to undo\" when `blocked`.")]
    blocked: Annotated[bool, F("No move of the batch can go back: the Undo button is off (`undoable` is 0).")]
    blocked_text: Annotated[str | None, F("Why Undo is off (\"Nothing left to undo\"); null when it may run.")]


@shape
class MoveBatches(TypedDict):
    """`move_batches()`: the 20 newest move batches, newest first; empty while nothing was ever moved."""
    batches: Annotated[list[MoveBatch], F("The newest batches.")]
    total: Annotated[int, F("How many batches there are in all.")]


@shape
class UndoSkip(TypedDict):
    """Why a move can't go back."""
    reason: Annotated[str, F("The code: `offline`, `not_found`, `name_taken` as for a tidy-up, or `moved_on`, "
                             "`place_taken`, `playlist_renamed`.")]
    text: Annotated[str, F("The plain words to show.")]


UndoRow = _record("UndoRow", "One move an undo would make.", {
    "label": Annotated[str, F("The file's or folder's name.")],
    "kind": Annotated[Literal["file", "folder"], F("`folder`: a folder rename going back.")],
    "files": Annotated[int | None, F("For a folder row how many files are in it now, else the count the rename "
                                     "carried; null for a file row.")],
    "from": Annotated[str, F("Where it is now.")],
    "to": Annotated[str, F("Where it goes back to.")],
    "from_text": Annotated[str, F("`from` as the page says it: \"Library\" for `\"\"`, else the folder.")],
    "to_text": Annotated[str, F("`to` as the page says it: \"Library\" for `\"\"`, else the folder.")],
    "name_text": Annotated[str, F("The row's name: a folder row \"{label}, the whole folder\", a file row its label.")],
    "skip": Annotated[UndoSkip | None, F("Why it can't go back, else null.")],
})


@shape
class UndoPreview(TypedDict):
    """`undo_preview(batch_id)`: what undoing a batch would do, move by move."""
    batch_id: Annotated[int, F("The batch.", shown=False)]
    title: Annotated[str, F("The batch's title.")]
    rows: Annotated[list[UndoRow], F("One row per move.")]
    moving: Annotated[int, F("How many files go back.")]
    warning: Annotated[list[str], F("Lines for the confirmation (rekordbox; for a folder rename also that the folder "
                                    "and the playlist get their old name back).")]
    nothing_left: Annotated[bool, F("No row can go back: the page offers no Undo.")]
    going_text: Annotated[str, F("How many of the rows go back, for the list's head: \"{going} of {rows} go back\".")]
    going: Annotated[int, F("How many rows go back (those with no `skip`).")]
    nothing_left_text: Annotated[str | None, F("\"Nothing left to undo\" when no row can go back (`nothing_left`), else null.")]
    confirm_text: Annotated[str, F("The confirm button: \"Move 2 files back\" over `moving`.")]
    skipped: Annotated[int, F("How many rows can't go back (those with a `skip`); `going` and `skipped` add up to the "
                              "rows.")]
    undone_by: NotRequired[Annotated[int, F(
        "The id of the undo batch that put these moves back already, when nothing of them can go back now (the "
        "undo refuses it). Absent otherwise.", shown=False)]]


SkippedMove = _record("SkippedMove", "A move that was not made.", {
    "label": Annotated[str, F("The file's or folder's name.")],
    "from": Annotated[str, F("Where it is.")],
    "to": Annotated[str, F("Where it would have gone.")],
    "reason": Annotated[str, F("The code.")],
    "tone": Annotated[MarkTone, F("`problem` for `failed`, else `warn`.")],
    "text": Annotated[str, F("The plain words: those of `tidy_preview`'s and `undo_preview`'s `skip`, plus `in_place` "
                             "\"Nothing to move: the playlist order doesn't put it anywhere else now\", `changed` "
                             "\"Changed since the list was shown\", `failed` \"Couldn't move it: {why}\" and `stopped` "
                             "\"Not moved: the moves were stopped first\".")],
})


@shape
class BatchResult(TypedDict):
    """What a move batch tells the page: `tidy_up`, `undo_moves` and each item of `save_playlists`' `batches` finish
    with it (also with problem `stopped`, then `stopped` is true). Files never change their names in a move batch: only
    their folder changes."""
    batch_id: Annotated[int | None, F("The batch's id; null when nothing was asked to move or nothing moved (a batch in "
                                      "which nothing moved is not kept).", shown=False)]
    title: Annotated[str, F("The batch's title.")]
    moved: Annotated[int, F("How many files moved (a folder rename counts the files it carried).")]
    headline: Annotated[str, F("The sentence to show: \"Moved {n} files.\" / \"Moved 1 file.\" (an undo: \"... back.\"), "
                               "plus \" {k} not moved:\" when some were skipped.")]
    skipped: Annotated[list[SkippedMove], F("The moves not made.")]
    stopped: Annotated[bool, F("The user stopped it.")]
    undo_blocked_text: Annotated[str | None, F("Why the result's Undo is off: \"Nothing left to undo\" when no batch was kept "
                                               "(`batch_id` null); null when it may run.")]
    new_since_plan: NotRequired[Annotated[list[str], F(
        "With `--plan`: the files (`file:<id>`) the plan had not seen, not moved. Absent when there are none.")]]


@shape
class SavePlaylistsResult(TypedDict):
    """The result of `save_playlists`."""
    version: Annotated[str, F("The playlists' new version.", shown=False)]
    batches: Annotated[list[BatchResult], F("The move batches the save made, if any.")]
    skipped: NotRequired[Annotated[list[SkippedMove], F(
        "The folder renames and file moves the save was told to make that changed since the plan (or, without a plan, "
        "since the command began): `reason` `changed`, none of them made; the batches' own `skipped` are the moves "
        "that failed when run. Absent when there are none; the outcome is then `partial`.")]]
    moved: Annotated[int, F("The files moved over all the `batches`.")]
    moves_skipped: Annotated[list[SkippedMove], F("The moves not made in every batch, in batch order (the `skipped` "
                                                  "above are the ones left out before it ran).")]
    undo_batch: Annotated[int | None, F("The one batch Undo goes to when exactly one batch moved files, else null.",
                                        shown=False)]
    undo_list: Annotated[bool, F("More than one batch moved files: Undo opens Recent moves.")]
    undo_blocked_text: Annotated[str | None, F("Why Undo is off: \"Nothing left to undo\" when no batch moved files "
                                               "(`undo_batch` null and `undo_list` false); null when it may run.")]
    new_since_plan: NotRequired[Annotated[list[str], F(
        "The offers (item keys) the plan, or without a plan the command's start, had not seen: not done. Absent when "
        "there are none.")]]


SaveFiles = _record("SaveFiles", "`save_playlists`' third argument: the answer to the save question.", {
    "choice": Annotated[Literal["leave", "move"], F("The answer to the save question.")],
    "renames": NotRequired[Annotated[list[tuple[str, str]], F(
        "The folder renames to do on disk, `[old, new]`; absent: every rename the question offers.", shown=False)]],
    "moves": NotRequired[Annotated[list[tuple[int, str]], F(
        "The files to move, `[file_id, from_path]`; absent: every file the question ticks that no offered rename "
        "carries.", shown=False)]],
    "no_rename": NotRequired[Annotated[bool, F(
        "True: no folder is renamed on disk; the files a rename would carry move one by one.", shown=False)]],
    "no_moves": NotRequired[Annotated[list[tuple[int, str]], F(
        "Every offered move but these, `[file_id, from_path]`.", shown=False)]],
})


@shape
class KeepFileResult(TypedDict):
    """The result of `keep_file`, also of a job that stopped after some moves (then `kept_track` is null)."""
    results: Annotated[list[Result], F("One report line per file that went to Superseded/, in the order they moved: "
                                       "`section` `replaced`, `path` where the file went (relative to the music "
                                       "folder). Fewer than the group's other files when a move stopped the job.")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]
    kept_track: Annotated[str | None, F("The key of the song the kept file belongs to afterwards (a playlist song may "
                                        "have taken the file over from an own song); null when the file is linked to "
                                        "no song, or the job stopped before the end.")]


# --- the change a playlist edit would make ---

ChangeReroute = _extend(PlaylistTrack, "ChangeReroute", "A track without a file yet that will land in another folder.", {
    "from": Annotated[str, F("The folder it would have gone to.")],
    "to": Annotated[str, F("The folder it will go to.")],
})


@shape
class ChangePreviewTidy(TypedDict):
    """The files this change would put in another folder."""
    headline: Annotated[str, F("\"{n} files would sit in a different folder\" over every row. Only a preview with no save "
                               "question shows it: the save question's own heading follows the person's switches, so "
                               "the window counts it itself, in the same words (`words.save_headline`, pinned by one "
                               "case file).")]
    rows: Annotated[list[TidyRow], F("The files, each with `by_rename` set when a rename on disk would move it.")]
    rekordbox: Annotated[list[str], F("What to tell the person about rekordbox when the files move (the same notes as "
                                      "the tidy-up preview's).")]
    undo_note: Annotated[str, F("That the move can be undone afterwards.")]
    count_text: Annotated[str | None, F("\"{n} files move from A to B.\" over the files the answer to the save question "
                                        "moves: with no `files` the default save (every offered rename as one route of "
                                        "its files, then the ticked rows no offered rename carries), else that answer; "
                                        "null when it moves nothing (`leave`).")]


SaveItem = _record("SaveItem", "One choice the save question offers: a folder rename or a file move, with the id "
                   "`--rename`, `--move`, `--no-move` and `--plan` name it by.", {
    "key": Annotated[str, F("The id to name it by: `rename:<old folder>` or `file:<id>`.")],
    "kind": Annotated[Literal["rename", "move"], F("A folder rename on disk, or one file moved.")],
    "from": Annotated[str, F("The folder it leaves, relative to Library/ (a rename: the old name).")],
    "to": Annotated[str, F("The folder it goes to, relative to Library/ (a rename: the new name).")],
    "file_id": Annotated[int | None, F("A move: the file's id; null for a rename.", shown=False)],
    "from_path": Annotated[str | None, F("A move: the file's path now; null for a rename.")],
    "ticked": Annotated[bool, F("`--files move` alone makes it (a move: unless a chosen rename carries it).")],
    "by_rename": Annotated[str | None, F("A move: the old folder whose rename on disk carries this file; else null.")],
    "files": Annotated[int | None, F("A folder rename: how many files it carries; null for a move.")],
})


@shape
class ChangePlanExtra(TypedDict):
    """What the plan of a change's dry run keeps beside its items."""
    version: Annotated[str, F("The version of playlists.txt the dry run read: what `--plan` holds the file to.")]
    change: Annotated[str, F("Which change it was (the list it leaves, hashed): a plan binds no other change.")]


@shape
class PlaylistOp(TypedDict):
    """One change to playlists.txt, as `preview_playlist_change` and `save_playlists` take it: `op` and the keys that
    kind of change uses. `add` needs `url`; `remove`, `enable` and `disable` need `playlist`; `rename` needs `playlist`
    and `folder`; `move` needs `playlist` and `to`; `edit` needs `file`. Any other key is refused."""
    op: Annotated[Literal["add", "remove", "rename", "move", "enable", "disable", "edit"],
                  F("What the change does: add a playlist, remove one, rename its folder, move it to another place, "
                    "switch it on or off, or replace the whole list with a file's.")]
    url: NotRequired[Annotated[str, F("`add`: the playlist's link, as it was copied (the clean link is what is "
                                      "written).")]]
    playlist: NotRequired[Annotated[str, F(
        "The playlist the change is about: its folder name (any case), its link, or `playlist:<folder>` for a folder "
        "that looks like a link or a flag.")]]
    folder: NotRequired[Annotated[str, F("`add`: the new playlist's folder name. `rename`: its new folder name.")]]
    at: NotRequired[Annotated[int, F("`add`: the place in the list, from 1 at the top; absent: the end.")]]
    to: NotRequired[Annotated[int, F("`move`: the place to move to, from 1 at the top.")]]
    off: NotRequired[Annotated[bool, F("`add`: put it in switched off.")]]
    file: NotRequired[Annotated[str, F("`edit`: the full path of a playlists file whose lines replace the list; read "
                                       "when the change is made.")]]


MoveRoute = _record("MoveRoute", "The tracks without a file that land in another folder by one route.", {
    "from": Annotated[str, F("The folder they would have gone to.")],
    "to": Annotated[str, F("The folder they go to.")],
    "tracks": Annotated[list[ChangeReroute], F("The tracks on this route, in the backend's order.")],
})


@shape
class ChangePreview(TypedDict):
    """`preview_playlist_change(lines, op, read_unread, files)`: what saving the playlist lines (or making the change `op` to
    the file's lines) would do. With `read_unread` (the window) a switched-on line not read yet is read once through
    its service's reader; a service that is not connected, or a playlist its service won't show, is skipped without an
    error. Without it nothing is read: such a line is in `unknown`. `files` (the save's answer to the save question) changes
    nothing but the `tidy` part's `count_text`."""
    kind: Annotated[ChangeKind, F("What the edit does.")]
    headline: Annotated[str, F("Ready to show.")]
    folders: Annotated[list[ChangePreviewFolder], F("The folders the change touches, each with its counts; `shown` says "
                                                    "which are a change to show (a switched-off playlist's folder has "
                                                    "`after` 0 and is not).")]
    folders_text: Annotated[str | None, F("\"1 folder changes\" / \"{n} folders change\" over the `folders` that are "
                                          "`shown`; null when none is.")]
    tidy: Annotated[ChangePreviewTidy | None, F("The files this change would put in another folder, null when none.")]
    renames: Annotated[list[RenameOffer], F("The folder renames on disk the save could do.")]
    routes: Annotated[list[MoveRoute], F("The tracks without a file yet that will land in another folder, grouped by "
                                         "route, the biggest route first, equal ones in the backend's order: each "
                                         "track is in exactly one route.")]
    reroutes_text: Annotated[str | None, F("\"1 track moves\" / \"{n} tracks move\" over the tracks of `routes`; null "
                                           "when none.")]
    new_downloads: Annotated[int, F("How many tracks are new to download.")]
    days: Annotated[int, F("How many days of downloads that is.")]
    stopped: Annotated[int, F("How many songs a switched-off playlist stops syncing.")]
    unknown: Annotated[list[str], F("The lines whose playlist is not known.")]
    unknown_text: Annotated[str | None, F("`unknown` on one line, \" · \" between them; null when there is none.")]
    checklist: Annotated[list[str], F("Three or four lines for the confirmation.")]
    checklist_text: Annotated[str, F("`checklist` as one sentence, each line ending in a full stop.")]
    problem: Annotated[str | None, F("What is wrong with the lines (Save would be refused), else null.")]
    lines: Annotated[list[PlaylistLine], F("The lines after the change: the lines asked about, or the file's lines "
                                           "with the change `op` made.")]
    changed: Annotated[PlaylistLine | None, F("The line the change `op` wrote: the new line of an `add`, the line a "
                                              "`rename`, `enable` or `disable` changed; null for any other change "
                                              "and for lines asked about without an `op`.")]
    version: Annotated[str, F("The version of playlists.txt this preview was made on: what `save_playlists` checks.",
                              shown=False)]
    items: Annotated[list[SaveItem], F("Every offered folder rename and file move, each with its id; `--rename`, "
                                       "`--move`, `--no-move` and `--plan` name them. No window page reads it yet.")]
    plan_extra: NotRequired[Annotated[ChangePlanExtra, F(
        "With `op` only: what the dry run's plan keeps beside its items. The command line keeps it in the plan and "
        "does not print it.", shown=False)]]
    next: NotRequired[Annotated[list[FailNext], F(
        "What to run next on the command line: `playlist check <link>` for each line not read yet and, for a change "
        "(`op`), the command that makes it. The window ignores it.")]]


# --- watched folders and the import ---

ImportPhase = alias("ImportPhase", Literal["scan", "facts", "tags", "sound", "link"],
                    doc="A phase of the import (`ImportProgress` events).")
ImportFolderProblem = alias(
    "ImportFolderProblem",
    Literal["not_absolute", "not_a_folder", "system_folder", "inside_app", "is_support_dir", "not_writable",
            "not_readable", "not_found", "music", "holds_music", "watched", "already"],
    doc="Why a folder can't be watched: a `FolderProblem`, or `not_readable`, `not_found`, `music` (inside the music "
        "folder), `holds_music` (holds it), `watched` (inside a watched folder) or `already`.")


@shape
class WatchedFolderRow(TypedDict):
    """A watched folder: the Library (always `online`, `scanning` while an import looks for files) or an import
    folder."""
    id: Annotated[int, F("The folder's id.", shown=False)]
    path: Annotated[str, F("The folder's path.")]
    path_text: Annotated[str, F("`path` as the page says it (words.short_path): `~` for the home folder, `~/Music/X` "
                                "under it, any other path whole.")]
    name: Annotated[str, F("Its name (\"Library\" for the Library).")]
    label_text: Annotated[str, F("The folder as a sentence names it (words.folder_label): `name`, with its short path "
                                 "when another watched folder has the same name, case-blind (\"Crates (~/Music/Crates)\").")]
    remove_text: Annotated[str | None, F("The Remove button's name and tooltip (words.remove_row_text): \"Remove \" and "
                                         "`label_text`; null for the Library, which is never removed.")]
    kind: Annotated[Literal["library", "import"], F("The Library or an import folder.")]
    state: Annotated[Literal["online", "offline", "missing", "scanning", "importing"], F(
        "`offline`: its drive is not connected; `missing`: the folder is not a folder now (moved, renamed or "
        "deleted); `scanning`: an import is looking for files; `importing`: one runs and this folder has files it "
        "has not finished.")]
    state_text: Annotated[str, F("The state in words (words.folder_state): \"Always watched\" for the Library, \"Online\", "
                                 "\"Offline: connect the drive\", \"Importing · 1,240 waiting\"; an import never puts its "
                                 "run's numbers here, only how many of this folder's files wait.")]
    tone: Annotated[MarkTone | None, F("The row's mark: `good` readable, `warn` offline or not found (it keeps its "
                                       "files, it only waits); null while an import works on it (the window draws a "
                                       "spinner).", shown=False)]
    files: Annotated[int, F("The tracks the folder lists, the same number the sidebar shows for it.")]
    files_text: Annotated[str, F("`files` as the row says it (words.files_count): \"1 file\", \"1,240 files\".")]
    waiting: Annotated[int, F("Files the import still works through (not read yet, or not sound-checked).")]
    unreadable: Annotated[int, F("Files it could not read.")]
    crates: Annotated[list[Crate], F("All the folder's crates in label order, hidden ones too, with the user's "
                                     "switches applied (Settings' switches); the Library row has none.")]
    too_many: Annotated[bool, F("More than 25 crates, so they start hidden.")]
    too_many_text: Annotated[str | None, F("With `too_many`: how many folders with music there are and how to choose "
                                           "among them (words.crates_too_many_note); null otherwise.")]
    crate_switches: Annotated[bool, F("An import folder with at least one crate: Settings opens its crate switches on "
                                      "a pick.", shown=False)]


@shape
class UnreadableFile(TypedDict):
    """A file the import could not read."""
    folder_id: Annotated[int | None, F("The id of its folder.", shown=False)]
    path: Annotated[str, F("The file's path.")]
    name: Annotated[str, F("The file's own name (the last part of `path`).")]
    where_text: Annotated[str, F("Where it is, not its name again (words.unreadable_where): its folder inside the "
                                 "watched folder, the watched folder's name when it lies at its top or outside it, the "
                                 "short path of its own folder when the watched folder is not known.")]
    reason: Annotated[str, F("Why, in words (\"macOS doesn't let Discjockey read it\", \"Discjockey can't find sound "
                             "it can read in it\", \"The file is empty\").")]


@shape
class WatchedFolders(TypedDict):
    """`watched_folders()`: the Library first, then the import folders by id. The live phase and counts of an import
    come from the `ImportProgress` event, not from here."""
    folders: Annotated[list[WatchedFolderRow], F("The watched folders.")]
    unreadable: Annotated[list[UnreadableFile], F("The files it could not read, in the Library and every import "
                                                  "folder.")]
    waiting: Annotated[int, F("The files an import would work through now (offline drives' left out).")]
    stopped: Annotated[bool, F("The user stopped an import (kept in library.db until Continue import): offer Continue import.")]
    watching: Annotated[bool, F("At least one import folder is watched (Setup's Your existing music is done).")]
    unreadable_text: Annotated[str | None, F("The head of the list of unreadable files (words.unreadable_label): "
                                             "\"Couldn't read (3)\"; null when there are none.")]
    row: Annotated[SettingsRowLine, F("Settings' `folders` row (words.folders_row_line): a folder away says so (`warn`: "
                                      "\"Music is offline\", \"Music isn't found\"), none watched says \"Library only\" "
                                      "(`none`), else the count and the files (`good`: \"2 folders · 1,240 files\"). "
                                      "While an import runs the window says the live event's `text` instead.")]


@shape
class ImportStatus(TypedDict):
    """`import_status()`: the import card as data, for Settings' Watched folders, Setup's Your existing music and
    `import status`."""
    state: Annotated[Literal["idle", "running", "stopped", "done", "failed"], F(
        "`running` while an import job runs (in any process); else `stopped` (the user stopped one and files wait); "
        "else `done` or `failed` (this process's own last import ended well / with a message, not stopped: a command "
        "line process has none); else `idle`.")]
    job_id: Annotated[str | None, F("The running import's job id (this window's or another process's: `stop` with it ends "
                                    "it); null while none runs.", shown=False)]
    stopping: Annotated[bool, F("A stop was asked and the running import has not ended yet (its current step finishes "
                                "first); false while none runs.")]
    phase: Annotated[ImportPhase | None, F("The running import's phase; null while none runs.")]
    state_text: Annotated[str | None, F("The card's line for its state (\"Reading tags · 340 of 1,500\", \"Import stopped "
                                        "with 12 files to go. It carries on where it stopped.\", \"Imported 1,240 "
                                        "files.\", a failure's message); null when idle.")]
    share: Annotated[float | None, F("The bar's fill, 0 to 1, while the phase counts files (`facts`, `tags`, `sound`); "
                                     "null for looking for files, linking, or no files in the phase.")]
    waiting: Annotated[int, F("The files an import would work through now.")]
    can_continue: Annotated[bool, F("\"Continue import\" is offered: files wait and no import runs.")]
    tone: Annotated[CardTone, F("`good` when done, `problem` when failed, else `default`.")]
    mark_tone: Annotated[MarkTone, F("The colour of the card's mark: `good` when done, `problem` when failed, else "
                                     "`warn` (running, stopped; idle has no mark).")]


@shape
class ImportFolderCheck(TypedDict):
    """What `check_import_folder(path)` found; it changes nothing."""
    path: Annotated[str, F("The resolved folder.")]
    exists: Annotated[bool, F("Whether the folder is there.")]
    usable: Annotated[bool, F("Whether it can be watched; false: `problem` names why.")]
    problem: Annotated[ImportFolderProblem | None, F("Why it can't be watched, else null.")]
    kind: Annotated[Literal["import"] | None, F("`import` for a usable folder, else null.")]
    message: Annotated[str | None, F("The refusal's words, else null.")]
    merges: Annotated[list[str], F("The paths of the watched folders inside it that it would take over (their files "
                                   "and links are kept).")]
    merge_hints: Annotated[list[str], F("One line each (\"{name} is inside it and becomes part of it.\").")]


@shape
class RemovedFolder(TypedDict):
    """The result of `remove_watched_folder` (job `folders`): what it took away."""
    name: Annotated[str, F("The folder's name.")]
    files: Annotated[int, F("The folder's file count.")]
    redownload: Annotated[int, F("The playlist songs whose only file is there (they download again at the next "
                                 "sync).")]


@shape
class RemovalPreview(TypedDict):
    """`removal_preview(folder_id)`: what removing the folder takes away, and the question before it."""
    name: Annotated[str, F("The folder's name.")]
    files: Annotated[int, F("The folder's file count.")]
    redownload: Annotated[int, F("The playlist songs whose only file is there (they download again at the next "
                                 "sync).")]
    confirm: Annotated[Confirm, F("The question the window asks (`removal_title`, `removal_body`: the folder's short "
                                  "path leads the body when another watched folder has the same name), tone `danger`.")]


@shape
class ImportResult(TypedDict):
    """The result of the `import` job (`add_watched_folder`, `start_import`), also of a stopped one (`stopped` true)."""
    files: Annotated[int, F("The files imported (read in either pass, not unreadable now).")]
    own_songs: Annotated[int, F("The user's own songs found.")]
    sound_checked: Annotated[int, F("The files whose sound was checked.")]
    unreadable: Annotated[int, F("The files it could not read.")]
    left: Annotated[int, F("The files the next import still works through.")]
    stopped: Annotated[bool, F("The user stopped it.")]
    link_note: Annotated[str | None, F("The words of a link that did not happen, else null.")]


# --- the AIFF plan ---

AiffKind = alias(
    "AiffKind", str,
    doc="The kind of an item in the panel's order: `flac`, `wav`, `alac`, `aiff_hires` (an AIFF that is not 16-bit / "
        "44.1 kHz), `tags` (a 16/44.1 AIFF whose tags are not the download's), `name` (a rename), `wavpack`, `ape`, "
        "`tta`, `mp3`, `aac`, `opus`, `vorbis`, then any other codec by its own name.")


@shape
class AiffScopeTracks(TypedDict):
    """A selection of songs."""
    kind: Annotated[Literal["tracks"], F("The selection.", shown=False)]
    tracks: Annotated[list[str], F("The songs' keys, each song once.", shown=False)]


@shape
class AiffScopeLossless(TypedDict):
    """A view's own lossless files, as `library()` lists them without filter or search."""
    kind: Annotated[Literal["lossless"], F("A view's lossless files.", shown=False)]
    view: Annotated[LibraryView, F("Which view.", shown=False)]
    key: Annotated[str | None, F("The playlist or folder; null for `all` and `unlisted`.", shown=False)]


@shape
class AiffScopeCdj(TypedDict):
    """To-do's \"Won't play well on CDJs\" group."""
    kind: Annotated[Literal["cdj"], F("The CDJ group.", shown=False)]


AiffScope = alias(
    "AiffScope", AiffScopeTracks | AiffScopeLossless | AiffScopeCdj,
    doc="What `aiff_plan`, `convert`, `rename` and `make_aiff` take: a selection, a view's lossless files, or the CDJ "
        "group.")


@shape
class AiffPlanScopeTracks(AiffScopeTracks):
    """The plan's scope for a selection."""
    label: Annotated[str, F("\"Selection\".")]


@shape
class AiffPlanScopeLossless(AiffScopeLossless):
    """The plan's scope for a view."""
    label: Annotated[str, F("The view's title.")]


@shape
class AiffPlanScopeCdj(AiffScopeCdj):
    """The plan's scope for the CDJ group."""
    label: Annotated[str, F("\"Won't play well on CDJs\".")]


AiffPlanScope = alias("AiffPlanScope", AiffPlanScopeTracks | AiffPlanScopeLossless | AiffPlanScopeCdj,
                      doc="The scope as asked plus its `label`.")

AiffPlanItem = _record(
    "AiffPlanItem",
    "One file the run would change. `path`, `new_path` and `superseded` are relative to the music folder (an own file "
    "in a watched folder: absolute).",
    {
        "track": Annotated[str, F("The song's key.", shown=False)],
        "name": Annotated[str, F("The song's \"Artist – Title\".")],
        "action": Annotated[Literal["convert", "rename"], F("What the run does.")],
        "kind": Annotated[AiffKind, F("The kind of item.", shown=False)],
        "kind_text": Annotated[str, F("What happens to this file, in its kind's words (\"FLAC → AIFF\", "
                                      "\"Clean name only\").")],
        "from": Annotated[str, F("The format line (\"FLAC · 24-bit · 96 kHz\", \"MP3 · 44.1 kHz · 320 kbps\").")],
        "path": Annotated[str, F("The file now.")],
        "new_path": Annotated[str, F("Where it will be (a Convert whose AIFF takes the name the old file held ends at "
                                     "the old path).")],
        "superseded": Annotated[str | None, F("Where the old file goes (Convert only); null for a rename.")],
        "bytes": Annotated[int, F("The room the render needs; a rename needs none.")],
        "cdj": Annotated[CdjWords | None, F("What the CDJs refuse in the file, or null.")],
    })


@shape
class AiffLeft(TypedDict):
    """A file of a `tracks` scope that is left as it is."""
    track: Annotated[str, F("The song's key.", shown=False)]
    name: Annotated[str, F("The song's \"Artist – Title\"; its key for a song the records don't know.")]
    reason: Annotated[str, F("An `EligibleReason` key (`named_already`, `downloaded`, `needs_convert`, `away`, ...).")]
    message: Annotated[str, F("Its words.")]


@shape
class AiffPlanWaiting(TypedDict):
    """Files that can't run now but may later."""
    reason: Annotated[str, F("Why they wait.")]
    message: Annotated[str, F("Its words.")]
    n: Annotated[int, F("How many files.")]


@shape
class AiffPlanKind(TypedDict):
    """A kind of item with files."""
    kind: Annotated[AiffKind, F("The kind.", shown=False)]
    label: Annotated[str, F("The panel's line (\"FLAC → AIFF\", \"New tags\", \"Clean name only\").")]
    n: Annotated[int, F("How many items.")]


@shape
class AiffPlanSpace(TypedDict):
    """The room the new files need on one drive."""
    drive: Annotated[str, F("A folder on the drive.", shown=False)]
    needed: Annotated[int, F("Bytes needed.", shown=False)]
    free: Annotated[int, F("Bytes free.", shown=False)]
    enough: Annotated[bool, F("Whether the room is enough; `run.blocked_text` says which drive is short.",
                              shown=False)]
    needs_text: Annotated[str, F("\"Needs 1.2 GB on Example Drive\": the room needed and the drive's name.")]
    free_text: Annotated[str, F("\"412.3 GB free\".")]


@shape
class AiffPlanRekordbox(TypedDict):
    """rekordbox as the plan found it."""
    state: Annotated[Literal["ready", "none", "unreadable"], F("What rekordbox's library is like.")]
    running: Annotated[bool, F("Whether rekordbox runs.")]
    needs_closed: Annotated[bool, F("True when an item's file is in rekordbox's library: it must be closed.")]
    writing: NotRequired[Annotated[bool, F("Only present (true) when a writer held `rekordbox.lock`: the plan took "
                                           "the cached state and no lookup of rekordbox's tracks.")]]


@shape
class AiffPlan(TypedDict):
    """The read-only plan behind a selection's Convert, Rename, Make all lossless files AIFF and the CDJ group's
    Convert all (`aiff_plan.AiffPlan.to_dict`, with the text and the button of `views.aiff_plan_words`)."""
    title_text: Annotated[str, F("What the plan is about: \"3 tracks selected\", \"2 files for CDJs\", \"Make all "
                                 "lossless files AIFF\".", shown=False)]
    sub_text: Annotated[str, F("The line under it, how many can change or where: \"2 can become clean AIFF\", "
                               "\"Convert all · 2\", \"in Hard Bounce\", \"Nothing to change\".", shown=False)]
    empty_text: Annotated[str | None, F("The plan has no file to change and none left out: \"Every lossless file "
                                        "here is a clean AIFF already.\", of a Rename \"Nothing to rename: …\"; null "
                                        "otherwise.", shown=False)]
    run: Annotated[Action | None, F("The button that runs the plan (Convert, Rename, Make AIFF) with the command that "
                                    "does the same; null with no file to change. Blocked for a drive that is too full "
                                    "or for rekordbox being open while it holds a file of the plan.")]
    blocked_tone: Annotated[Literal["problem", "muted"] | None, F(
        "The colour of `run.blocked_text`: `problem` for a drive that is too full, which takes more than a click, "
        "`muted` for rekordbox being open; null when it can run.", shown=False)]
    scope: Annotated[AiffPlanScope, F("The scope as asked plus `label`.")]
    items: Annotated[list[AiffPlanItem], F("The files the run would change, in order.")]
    skipped: Annotated[list[AiffLeft], F("A `tracks` scope only: the songs left as they are.")]
    waiting: Annotated[list[AiffPlanWaiting], F("A view and the CDJ group only (a selection names each such file in "
                                                "`skipped`): the files that can't run now but may later, each once and "
                                                "never an item, in the order away, file_missing, no_name, "
                                                "rekordbox_unreadable, cloud, rename_blocked, upgrade_waits.")]
    left_text: Annotated[str | None, F("The title of the files left as they are, with their number (\"3 left as they "
                                       "are\"): those of `skipped` or of `waiting`; null with none.")]
    format_text: Annotated[str | None, F("What every file becomes, \"Every file becomes a 16-bit/44.1 kHz AIFF, "
                                         "…\"; null when nothing is converted.")]
    outcomes: Annotated[list[Outcome], F("What stays and what goes: the cues, playlists and history are kept (only "
                                         "when rekordbox holds one of the files), and the originals go to "
                                         "Superseded/ (only for converts).")]
    lossy_text: Annotated[str | None, F("How many are lossy and what their AIFFs cost; null with none.")]
    kinds: Annotated[list[AiffPlanKind], F("The kinds with files, in the panel's order.")]
    lossy: Annotated[int, F("How many items have a lossy file now (their AIFF sounds the same, only the format "
                            "changes).", shown=False)]
    total: Annotated[int, F("How many items.")]
    space: Annotated[list[AiffPlanSpace], F("The room the new files need per drive; a rename needs none.")]
    superseded_bytes: Annotated[int, F("What `Superseded/` takes.", shown=False)]
    rekordbox: Annotated[AiffPlanRekordbox, F("rekordbox as the plan found it.")]


@shape
class AiffPlanAnswer(TypedDict):
    """The answer of `aiff_plan(scope)`."""
    plan: Annotated[AiffPlan, F("The plan.")]


ANSWERS: dict[str, str] = {
    "setup_status": "SetupStatus", "check_music_folder": "FolderCheck", "retry_music_folder": "MusicFolderAnswer",
    "set_music_folder": "MusicFolderSet", "rekordbox_status": "RekordboxStatusAnswer", "app_update": "AppUpdate",
    "downloads_view": "DownloadsViewAnswer", "find_logins": "FindLogins", "setup_check_tools": "SetupTools",
    "watched_folders": "WatchedFolders", "import_status": "ImportStatus", "check_import_folder": "ImportFolderCheck",
    "removal_preview": "RemovalPreview", "tidy_preview": "TidyPreview", "move_batches": "MoveBatches",
    "undo_preview": "UndoPreview", "search_candidates": "Candidates", "preview": "PreviewAnswer",
    "add_playlist": "AddedPlaylist", "preview_playlist_change": "ChangePreview", "aiff_plan": "AiffPlanAnswer",
    "setup_skip_import": "Empty",
    # J methods: the shape of the job's result
    "save_playlists": "SavePlaylistsResult", "tidy_up": "BatchResult", "undo_moves": "BatchResult",
    "add_watched_folder": "ImportResult", "remove_watched_folder": "RemovedFolder", "start_import": "ImportResult",
    "answer_same_song": "Empty", "keep_duplicates": "Empty", "keep_file": "KeepFileResult",
    "set_read_liked_music": "LikedMusicSet", "add_liked_music": "LikedMusicAdded", "set_auto_upgrade": "AutoUpgradeSet",
    "setup_account": "AccountSaved", "account_sign_in": "AccountSaved", "qobuz_check_login": "Empty",
    "spotify_sign_out": "Empty", "setup_forget_account": "AccountForgotten", "setup_save_client_id": "Empty",
    "setup_spotify_login": "SpotifyLogin", "setup_qobuz_login": "Empty", "setup_skip_qobuz": "Empty",
    "setup_skip_spotify": "Empty", "update_tools": "ToolsChange", "rollback_tools": "ToolsChange",
    "convert": "AiffBatchResult", "rename": "AiffBatchResult", "make_aiff": "AiffBatchResult",
    "batch_resume": "AiffBatchResult", "batch_undo": "UndoResult",
}
RESULTS: dict[str, str] = {
    "import": "ImportResult", "folders": "RemovedFolder", "answer": "Empty", "supersede": "KeepFileResult",
    "save_playlists": "SavePlaylistsResult", "tidy": "BatchResult", "undo_moves": "BatchResult",
    "setup_skip_qobuz": "Empty", "setup_skip_spotify": "Empty", "set_read_liked_music": "LikedMusicSet",
    "add_liked_music": "LikedMusicAdded", "set_auto_upgrade": "AutoUpgradeSet", "setup_account": "AccountSaved",
    "account_sign_in": "AccountSaved", "qobuz_check_login": "Empty", "spotify_sign_out": "Empty",
    "setup_forget_account": "AccountForgotten", "setup_save_client_id": "Empty",
    "setup_spotify_login": "SpotifyLogin", "setup_qobuz_login": "Empty", "update_tools": "ToolsChange",
    "rollback_tools": "ToolsChange", "aiff_batch": "AiffBatchResult", "batch_resume": "AiffBatchResult",
    "batch_undo": "UndoResult",
}

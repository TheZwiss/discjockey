"""The catalogue (issue 39, design §8.1): every `@bridge` method of `HubApi` and the command line word it answers to,
as data. The parser, `help --json`, the agent reference and the tests are generated from it, so a method no entry
names, or an entry no method has, fails a test (T1) instead of drifting.

One `Entry` is one command. A method that serves several commands has several entries (`track never` and
`track download` are `never_download` with `never` fixed to True and False; `upgrade list` is `todo` with `filter`
fixed). `kind` is design §5.2's: R read, RJ read that may use the network or run as a job, J write job, J-control
(stops a job), B brief save (no job, answers at once), W window only, dropped.

Flags are not written here. `effective_params(entry)` makes them from the method's signature (`inspect.signature`):
a parameter without a default is a positional, one with a default is `--its-name` (hyphens for underscores, a
trailing `_id` dropped: `plan_id` is `--plan`), a list parameter is a positional that takes many, and a dict
parameter has no word of its own (its entry says which `resolve` kind builds it), or, when it is a TypedDict, each key
the command takes has its word as `<param>.<key>` (`op.playlist`: `call._arguments` packs the given keys into the
dict). An entry's `params` overrides only what the design names differently. `fixed` binds arguments a command never takes from the user (a key of a TypedDict parameter too: `{"op.op": "rename"}`); `match` names the literal words (a login row's service) that pick
the entry when a command has several (`DISPATCH`).

`planned` is "phase N: VN.x" (the phase and the agent group that builds it, a letter allowed after the number: "phase 4: V4.1") while
the command is not built: T1 counts it as covered, the parser and `help --json` leave it out, and a row planned for a
finished phase fails a test. `_e` writes no row that is neither built nor window-only/dropped without its label: a row
nobody builds cannot be written. The group that builds a row drops its label (`built=True`). `pages` is the path of the
one list of an R entry's answer that `--json` cuts to a page (`--limit`, `--offset`; the envelope's `page` says where):
a key of the answer (`rows`), or dotted for a list inside it (`tidy.rows`; a missing or null part: nothing to page); a
read without it is never paged. An entry that answers another command's `--dry-run` pages that dry run the same way
(`dry_pages`). `locks` (design §6.1) names the locks a command takes,
per built entry (a later group fills it with its command; T10, tests/test_cli_locks.py, pins it); `schema` names the shape that
answers the method (`shapes.ANSWERS`, read when the entry is made), None while none is mapped."""
from __future__ import annotations

import inspect
import shlex
import typing
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from .. import missing as missing_rule
from . import select, shapes

Kind = Literal["R", "RJ", "J", "J-control", "B", "W", "dropped"]

# `scan`: the library lock for a moment, only when it is free: a playlists read's scan (`Jobs.scan_lock`)
LOCKS = ("library", "support", "rekordbox_w", "rekordbox_r", "scan")


@dataclass(frozen=True)
class Arg:
    """One argument of a command. `flag` is None for a positional (`positional=True`) or for an argument the command
    never asks for itself: its value is built from another argument by `resolve` (both False). `resolve` names the
    `HubApi.resolve` kind that turns what the user typed (a path, `last`, `folder:<path>`) into the method's argument;
    the command line never looks anything up itself. A `secret` is refused inside `call --args`. `required` is "a flag
    the command cannot do without" (`--to`, `--file`): a plain flag is generated from a parameter with a default, so
    only an entry can say it (see `required()`). `word` is what `help` and the usage errors print for the value when
    the parameter's name is not what a person types (a count is `N`, as in `--limit N`)."""
    flag: str | None = None
    positional: bool = False
    type: str = "str"
    many: bool = False
    resolve: str | None = None
    secret: bool = False
    required: bool = False
    word: str | None = None


@dataclass(frozen=True)
class Entry:
    method: str
    command: tuple[str, ...]
    kind: Kind
    locks: frozenset[str] = frozenset()
    needs_yes: bool = False
    dry_run: str | None = None          # the method that answers the command's --dry-run
    partial: frozenset[str] = frozenset()  # per-item states that make a run `partial` (filled by group 1.11)
    answers: frozenset[str] = frozenset()  # reasons the method answers with on its own rules, which no column above says (`cli/housekeeping.reasons_of` adds them)
    never: frozenset[str] = frozenset()    # reasons a column above would give that this command never answers (`sync run` waits for an open rekordbox: `rekordbox_open` is an item's state, not its answer)
    params: Mapping[str, Arg] = field(default_factory=dict)  # overrides of the generated flags only
    fixed: Mapping[str, object] = field(default_factory=dict)
    without: tuple[str, ...] = ()       # parameters of the method this command does not take: no word, no flag; `call` still passes them to the method
    match: Mapping[str, str] = field(default_factory=dict)  # words that pick this entry among a command's (a login row's service); not passed to the method
    cli_first: bool = False             # a method the command line needs and the window does not have yet
    planned: str | None = None
    pages: str | None = None            # the path (dotted for a nested list: `tidy.rows`) of the one list of the answer that `--json` pages (`--limit`, `--offset`); a write pages its `--dry-run`'s (`dry_pages`)
    example: str = ""
    schema: str | None = None           # the shape of the method's answer (hub/shapes), from `_e`


WINDOW_ONLY = {"pick_folder": "native_dialog", "quit": "closes_window", "retry_music_folder": "binds_folder"}
WINDOW_ONLY_REASONS = frozenset(("native_dialog", "closes_window", "binds_folder"))
DROPPED = frozenset(("media_url", "select", "setup_check_account"))

# Commands that run no engine method of their own: the command line's own words.
# The `job` words read the registry directly (`cli/follow.py`); the window's job methods below have no command of their own.
HOUSEKEEPING = (("help",), ("where",), ("app", "open"), ("app", "install-command"), ("call",), ("job", "list"),
                ("job", "show"), ("job", "follow"), ("job", "wait"), ("job", "stop"))

# What the window asks before it does a `needs_yes` command, and says under the question: `<command> -> words`. A
# command line that is run without `--yes` answers `refused`, `needs_yes` with these words as `message`; a command
# without a row says the reason's own words. The group that builds a `needs_yes` command adds its row (phase 6 moves
# the words into the entry's own `confirm`).
CONFIRM: dict[str, str] = {
    "upgrade discard": "Throw away the new versions? Your current files stay. These versions are not offered again.",
    "track undo": "Undo the last step of these tracks? Your old files go back where they were.",
    "batch undo": "Undo every step this batch did? Your old files go back where they were.",
    "folder remove": "Stop watching this folder? Discjockey forgets its files; the files stay where they are.",
    "version reject": "None of these? The current file moves to Superseded, and the next sync searches again. Your playlists stay as they are.",
    "missing dont-want": f"Don't want these songs? {missing_rule.FORGETS_MANY} Playlist songs are never downloaded again; "
                         "to get one back, say `track download <track>`.",
    "track trash": "Move these files to the Trash? Discjockey forgets their songs, and playlist songs are never "
                   "downloaded again. Finder's Put Back returns a file; Discjockey then adds it as a song of your own.",
    "setup music": "Use this folder as your music folder? Discjockey adds its folders next to any other files in it, and "
                   "your music stays where it is: to move it, move the folder in Finder first, then name the moved "
                   "folder.",
    "tools rollback": "Go back to the yt-dlp from before the last update? Use this when downloads got worse after it.",
    "login sign-out": "Sign out? Discjockey forgets which browser holds the login. Downloads use the free streams until "
                      "you sign in again; your browser stays signed in.",
    "login sign-out spotify": "Sign out of Spotify? Discjockey stops reading your playlists until you connect again.",
    "rekordbox restore": "Put rekordbox's whole library back as this backup holds it? Every change made in rekordbox "
                         "since is dropped. Your library as it is now is saved first.",
}


# The verb's own "all" (design §7.3): what `--all` of a command selects, `<command> -> verb` as `select.VERB_ALL` names it.
# A bulk command without a row has no `--all` (the parser does not offer it). The groups that build the other verbs add
# theirs (`aiff convert --all` is a scope, not a list of songs: it is not here, `ALL_METHOD` has it).
ALL_OF: dict[str, str] = {"upgrade apply": select.UPGRADE_ALL, "check done": select.CHECK_DONE,
                          "aiff rename": select.RENAME_ALL, "missing download": select.DOWNLOAD_AGAIN,
                          "missing dont-want": select.DONT_WANT}

# The commands for songs whose file is missing (issue 43): their `--all` is the Missing files group's, `all` split by action.
MISSING = ("missing download", "missing dont-want")


# The method that runs a verb's `--all` when it has one of its own (the window's button: `upgrade_all`), `<command> ->
# method`. Every other verb's `--all` is the songs `ALL_OF` selects, given to the verb's ordinary method.
ALL_METHOD: dict[str, str] = {"upgrade apply": "upgrade_all", "aiff convert": "make_aiff"}

# The AIFF commands (`aiff_plan` is their `--dry-run`), and what their `--all` takes besides: `--in C` (Make all lossless
# files AIFF in that view; Rename all in it), `--todo cdj` (Convert all: the CDJ group). Both are named by the Flags field.
AIFF = ("aiff convert", "aiff rename")
ALL_NARROWS: dict[str, tuple[str, ...]] = {"aiff convert": ("where", "todo"), "aiff rename": ("where",)}

# A command with a switch that runs another entry of the command: `<command> -> (the flag, the method the switch runs)`. The
# parser offers the flag, `call.choose` picks the switch's entry with it (the command's other entry without it) and
# `parser.SWITCH_WORDS` is what a line that gives the switch a word its entry does not take hears. `sync run
# --auto-upgrade-only` is the sync's last phase alone; `duplicate keep --all` is Keep all (no file stays apart). A switch
# whose flag is also a flag of its entry's parameters takes that parameter's value (`version use --link URL`: use_link's
# `url`): `switch_value` names it, a bare switch has none.
SWITCHES: dict[str, tuple[str, str]] = {"sync run": ("--auto-upgrade-only", "auto_upgrade_run"),
                                        "duplicate keep": ("--all", "keep_duplicates"),
                                        "version use": ("--link", "use_link")}


def switch_of(entry: "Entry") -> str | None:
    """The flag whose entry `entry` is (`--auto-upgrade-only` for `auto_upgrade_run`), None for any other entry."""
    flag, method = SWITCHES.get(" ".join(entry.command), (None, None))
    return flag if entry.method == method else None


def switch_value(command: str) -> str | None:
    """The parameter a command's switch carries a value for (`url` of `version use --link URL`): the key of the switch
    entry's `params` whose flag is the switch's flag; None for a bare switch or a command without one."""
    if (switch := SWITCHES.get(command)) is None:
        return None
    flag, method = switch
    return next((name for e in ENTRIES if e.method == method and " ".join(e.command) == command
                 for name, arg in e.params.items() if arg.flag == flag), None)


# How a command with several non-read entries picks the one that runs, `<command> -> the rule in words` (every such command
# has a row: tests/test_hub_catalog.py). The first four are in `call`/`parser` today; the rest are built by the groups that
# build those commands, which write the dispatch in `call.choose` and test it. `login ...` entries name their service in
# `Entry.match`.
DISPATCH: dict[str, str] = {
    "aiff convert": "`--all` runs make_aiff (ALL_METHOD), named songs or --rows run convert; --dry-run runs aiff_plan",
    "aiff rename": "rename runs the songs; --dry-run and `--all` run aiff_plan with only=rename",
    "upgrade apply": "`--all` runs upgrade_all (ALL_METHOD), named songs run upgrade with --way",
    "sync run": "`--auto-upgrade-only` runs auto_upgrade_run (SWITCHES), else start_sync",
    "batch undo": "the id kind of the first word: `aiff:N` runs batch_undo, `moves:N` runs undo_moves",
    "version use": "`--link URL` runs use_link, else a candidate runs use_candidate",
    "duplicate keep": "`--all` runs keep_duplicates (SWITCHES), else keep_file with the file id; --dry-run runs keep_preview",
    "login check": "the service word (`match_row`): qobuz runs qobuz_check_login, youtube or soundcloud run setup_account with the saved browser (`saved_browser`); another word is bad_args",
    "login sign-in": "the service word (`match_row`): spotify runs setup_spotify_login, youtube or soundcloud run account_sign_in; another word is bad_args",
    "login sign-out": "the service word (`match_row`): spotify runs spotify_sign_out, youtube or soundcloud run setup_forget_account; another word is bad_args",
    "login skip": "the service word (`match_row`): qobuz runs setup_skip_qobuz, spotify runs setup_skip_spotify; another word is bad_args",
}

# The commands whose entry is picked by the id kind of one positional (`call.choose` reads the typed id's kind): `<command> ->
# (the positional's name, the key of `ids.FORMS` that writes all its forms)`. `help` prints that form (`aiff:N|moves:N`)
# for the positional, not the form of the primary entry's own kind. Every such command is named in `DISPATCH` too.
BY_ID_KIND: dict[str, tuple[str, str]] = {"batch undo": ("batch_id", "batch")}

# The built methods that work without a bound music folder (every other one answers `refused`, `no_library` first): a
# fact `help --json` lists as the `no_library` reason. tests/test_cli_housekeeping.py runs every built read with none
# chosen to pin it (the writes among them, `set_auto_upgrade`, `set_sync_scope`, `set_read_liked_music`, `set_music_folder`
# and `setup_skip_import`, are pinned by tests/test_cli_settings_writes.py: they answer `ok` with none chosen; the tools
# jobs, `update_tools` and `rollback_tools`, by tests/test_cli_tools_app.py; the login writes `setup_skip_qobuz`,
# `setup_skip_spotify`, `setup_forget_account`, `spotify_sign_out`, `qobuz_check_login`, `setup_account`, `account_sign_in`,
# `setup_qobuz_login`, `setup_save_client_id` and `setup_spotify_login`, by tests/test_cli_logins.py).
NEEDS_NO_LIBRARY = frozenset(("settings_view", "rekordbox_status", "set_auto_upgrade", "sync_scope", "set_sync_scope",
                              "set_read_liked_music", "set_music_folder", "setup_skip_import", "setup_skip_qobuz", "setup_skip_spotify",
                              "setup_forget_account", "spotify_sign_out", "qobuz_check_login", "setup_account", "account_sign_in", "setup_qobuz_login", "setup_save_client_id", "setup_spotify_login", "check_music_folder", "setup_status", "setup_check_tools", "downloads_view", "find_logins", "app_update",
                              "open_external", "open_licenses", "open_privacy_settings", "doctor",
                              "update_tools", "rollback_tools"))  # Settings works before a folder is chosen

# What a run that reads the playlist services ends with besides its own refusals: the problem kinds of `run.SetupProblem`
# and `sources.SourceError` (`jobs.problem_of` hands them on as they are; each is a row of `outcomes.KIND_OUTCOME`).
# Not `config_invalid`: every command that works in a music folder can answer it (`housekeeping.column_reasons`)
SOURCE_ENDS = ("not_set_up", "login_expired", "offline", "playlist_unreadable", "login_failed", "qobuz_login_failed",
               "setting_off")

# The per-item states of an upgrade that make a finished run `partial` (design §4.3: a skipped or failed song)
UPGRADE_PARTIAL = ("skipped", "failed")
# ... of the Auto-upgrade phase alone: only a track that failed (a track that waits for rekordbox or was refused is not a failure, R24)
AUTO_UPGRADE_PARTIAL = ("failed",)
# ... of an undo: a track whose undo was refused (a file changed since, nothing to undo) or failed
UNDO_PARTIAL = ("refused", "failed")
# ... of Download again / Don't want it: a song that was skipped (its file came back, it gets the other action, ...)
MISSING_PARTIAL = ("skipped",)
# ... of the four switches (`track hide|unhide|never|download`): a song that was gone, or not in the sync plan
SWITCH_PARTIAL = ("skipped",)
# ... of a move batch's choices (`save_playlists`' folder renames and file moves): one that changed since the plan or the
# command's start and was left out. The moves are no `results` rows, so `HubApi._result_words` says it
MOVES_PARTIAL = ("skipped",)


def primary(entries: "list[Entry]") -> "Entry":
    """The entry a command runs and the parser takes its words from: the write when there is one (a `J` or `B` entry, the
    first), else a read that runs as a job, else the read (`aiff convert` has the read `aiff_plan` among its entries,
    which the write's `--dry-run` runs)."""
    return next((e for e in entries if e.kind in ("J", "B")), next((e for e in entries if e.kind != "R"), entries[0]))


def _is_built(entry: "Entry") -> bool:
    """Whether `entry` is a command the command line has now: not planned, and not a window-only or dropped row."""
    return not entry.planned and entry.kind not in ("W", "dropped")


def command_built(command: str) -> bool:
    """Whether the command line runs `command` (its words joined by spaces): an undo command that is not built yet is no
    undo to offer. A row without a word (a dry run another command runs) is no command."""
    return bool(command) and any(" ".join(e.command) == command and _is_built(e) for e in ENTRIES)


def typed(command: str, *words: str) -> str:
    """The command line a person types for a button: the built `command` ("aiff convert") and `words` (ids, flags,
    paths), quoted as a shell needs them. A command the catalogue doesn't have raises: the line must run."""
    if not command_built(command):
        raise ValueError(f"the catalogue has no command {command!r}")
    return f"{command} {shlex.join(words)}" if words else command


# The dry runs that read nothing a library scan holds: their answer says no `scan library` hint (`call._dry_run`)
NO_SCAN_HINT = frozenset(("limits_what_if", "check_music_folder"))


def entry_of(method: str, command: str) -> "Entry | None":
    """The entry of `method` whose command is `command` (a method that serves several commands has several entries)."""
    return next((e for e in by_method(method) if " ".join(e.command) == command), None)


def method_args(entry: "Entry", args: Mapping[str, object]) -> dict:
    """`args` without the words that picked `entry` (`entry.match`: `login skip qobuz`'s `service`): what the method gets.
    A job's record keeps them (`call.start_job`), the call and the worker both strip them here."""
    return {name: value for name, value in args.items() if name not in entry.match}


# The other lists of a dry run's answer that hold the same files as the paged one, `method -> their paths`: a page of the
# dry run carries the entries of its own rows, matched by `key`, never a whole list beside a cut one (`call.paged`)
PAGED_WITH: dict[str, tuple[str, ...]] = {"tidy_preview": ("items",), "preview_playlist_change": ("items",)}


def dry_pages(entry: "Entry") -> "Entry | None":
    """The entry whose answer is paged for `entry`'s `--dry-run` in `--json`: the entry of `entry.dry_run` (a write's
    dry-run method) or of `entry.method` itself (a read), when it names `pages`; else None. An entry that answers another
    command's `--dry-run` pages that dry run the same way."""
    method = entry.dry_run or entry.method
    return next((e for e in by_method(method) if e.pages), None)


def confirm_words(entry: "Entry") -> str | None:
    """The window's question for `entry`'s command, or None when no row names it (the reason's own words say it). A row
    that names its service (`login sign-out spotify`) has its own question first, else the command's."""
    command = " ".join(entry.command) or entry.method
    if entry.match and (own := CONFIRM.get(f"{command} {' '.join(entry.match.values())}")):
        return own
    return CONFIRM.get(command)


# --- the service word of a `login` command (`Entry.match`): which of the command's rows a typed word picks ---

def _rows_of(command: tuple[str, ...]) -> list[Entry]:
    """Every row of the catalogue (built or planned) whose command is `command`."""
    return [e for e in ENTRIES if e.command == command]


def match_key(command: tuple[str, ...]) -> str | None:
    """The name of the argument a command's `match` rows pick by (`service`), or None for a command whose rows name none.
    Every row of a command names the same key."""
    return next((key for e in _rows_of(command) for key in e.match), None)


def _plain_words(command: tuple[str, ...], key: str) -> list[str] | None:
    """The row of `command` without `match` takes the words of its `key` positional (its `word`'s `|` parts), or any word
    when the positional names none; None when the command has no such row."""
    row = next((e for e in _rows_of(command) if not e.match), None)
    if row is None:
        return None
    word = row.params[key].word if key in row.params else None
    return word.split("|") if word else []


def match_row(command: tuple[str, ...], given: str) -> Entry | None:
    """The row of `command` (built or planned) that the typed service word `given` picks: (1) the row whose `match` value
    it is; (2) else the row without `match` when its positional names no words or `given` is one of them; (3) else None.
    The parser and `call` both pick by this."""
    key = match_key(command)
    if key is None:
        return None
    rows = _rows_of(command)
    if (row := next((e for e in rows if e.match.get(key) == given), None)) is not None:
        return row
    plain = _plain_words(command, key)
    return next(e for e in rows if not e.match) if plain is not None and (not plain or given in plain) else None


def match_words(command: tuple[str, ...]) -> list[str]:
    """Every word a command's service positional takes: the words of its row without `match`, then the `match` values not
    listed yet (in the catalogue's order)."""
    key = match_key(command)
    words = list(_plain_words(command, key) or [])
    return words + [v for e in _rows_of(command) if (v := e.match.get(key)) is not None and v not in words]


def row_words(row: Entry) -> list[str]:
    """The service words one row of a `match` command takes: its own `match` value, or for the row without `match` the words of
    its positional (`youtube|soundcloud`; every word of the command when the positional names none)."""
    key = match_key(row.command)
    if key in row.match:
        return [row.match[key]]
    return _plain_words(row.command, key) or match_words(row.command)


def match_params(entries: "list[Entry]", signature: inspect.Signature) -> dict[str, Arg]:
    """The positional a command's `match` words stand for when the command it runs has none of its own: for each key of
    the built entries' `match` that `effective_params(primary(entries), signature)` lacks, a required positional whose
    word lists the values (`login skip` takes `service`, `qobuz|spotify`). Empty for every other command."""
    have = effective_params(primary(entries), signature)
    keys = dict.fromkeys(key for e in entries for key in e.match if key not in have)
    return {key: Arg(positional=True, required=True,
                     word="|".join(dict.fromkeys(e.match[key] for e in entries if key in e.match))) for key in keys}


def _e(method: str, command: str, kind: Kind, example: str = "", *, params: Mapping[str, Arg] | None = None,
       fixed: Mapping[str, object] | None = None, without: Iterable[str] = (), needs_yes: bool = False,
       dry_run: str | None = None, cli_first: bool = False, built: bool = False, locks: Iterable[str] = (),
       partial: Iterable[str] = (), match: Mapping[str, str] | None = None, planned: str | None = None, pages: str | None = None,
       answers: Iterable[str] = (), never: Iterable[str] = ()) -> Entry:
    """`built=True` is a command the command line has now (`planned` None); a group sets it when it lands its command.
    An entry that is neither built nor `W`/`dropped` must say `planned`, the group that builds it ("phase 4: V4.1").
    `partial`: the per-item states that end a finished run `partial` (design §4.3, R24). `answers` / `never`: what
    `help --json` lists as the command's reasons beyond what its columns say (`Entry.answers`, `Entry.never`; the
    method's own refusals are checked against them by tests/test_cli_reasons.py)."""
    if not built and kind not in ("W", "dropped") and not planned:
        raise ValueError(f"{method} {command!r}: a row that is not built needs the group that builds it (planned=)")
    return Entry(method=method, command=tuple(command.split()), kind=kind, needs_yes=needs_yes, dry_run=dry_run,
                 params=params or {}, fixed=fixed or {}, without=tuple(without), cli_first=cli_first,
                 locks=frozenset(locks), partial=frozenset(partial), answers=frozenset(answers), never=frozenset(never),
                 match=match or {},
                 planned=None if built or kind in ("W", "dropped") else planned, pages=pages, example=example,
                 schema=shapes.ANSWERS.get(method))


def _positional(resolve: str | None = None, *, many: bool = False, type: str = "str") -> Arg:
    return Arg(positional=True, type=type, many=many, resolve=resolve)


def _derived(resolve: str, type: str = "str") -> Arg:
    """An argument the command never asks for: built by `resolve` from another argument."""
    return Arg(type=type, resolve=resolve)


TRACKS = _positional("track", many=True)
TRACK = _positional("track")
NEVER_TRACKS = _positional("plan_track", many=True)  # a song of the records or of the sync plan (a planned download has no record yet)
SCOPE = {"scope": _derived("aiff_scope", "dict")}
GUARDS = {"loaded_version": Arg("--if-version", resolve="playlist_version"),
          "files.choice": Arg("--files", resolve="files_choice"),
          "files.renames": Arg("--rename", many=True, resolve="folder_rename"),
          "files.no_rename": Arg("--no-rename", type="bool"),
          "files.moves": Arg("--move", many=True, resolve="file_move"),
          "files.no_moves": Arg("--no-move", many=True, resolve="file_move")}
# the words of each change of playlists.txt (`playlist <op>`): the keys of `PlaylistOp` it takes, and its example
PLAYLIST_OPS = {
    "add": ({"op.url": _positional(), "op.folder": Arg("--folder"), "op.at": Arg("--at", type="int"),
             "op.off": Arg("--off", type="bool")},
            "playlist add https://soundcloud.com/someone/sets/a-set --folder A_set --dry-run"),
    "remove": ({"op.playlist": _positional()}, "playlist remove Powertrance --dry-run"),
    "rename": ({"op.playlist": _positional(), "op.folder": _positional()},
               "playlist rename Powertrance Power_Trance --dry-run"),
    "move": ({"op.playlist": _positional(), "op.to": Arg("--to", type="int", required=True)},
             "playlist move Powertrance --to 1 --dry-run"),
    "enable": ({"op.playlist": _positional()}, "playlist enable Powertrance --dry-run"),
    "disable": ({"op.playlist": _positional()}, "playlist disable Powertrance --dry-run"),
    "edit": ({"op.file": Arg("--file", resolve="local_path", required=True)},
             "playlist edit --file my-playlists.txt --dry-run"),
}


def _playlist_edits() -> list[Entry]:
    return [_e("save_playlists", f"playlist {op}", "J", example, params={**words, **GUARDS},
               fixed={"op.op": op, "lines": None}, dry_run="preview_playlist_change", built=True, locks={"library"},
               partial=MOVES_PARTIAL, answers=("needs_choice", "version_changed", "refused", "sync_running"))
            for op, (words, example) in PLAYLIST_OPS.items()]


def _crate_entries() -> list[Entry]:
    """`folder crates show|hide|default`: one method for one folder or several (`set_crates_shown`: one transaction),
    the engine stores the override only where it differs from the folder's default (D24). `set_crate_shown` is the
    window's one-folder save, kept for `call`."""
    out = [_e("set_crates_shown", f"folder crates {word}", "B", f"folder crates {word} Crate/House",
              params={"paths": _positional("crate", many=True)}, fixed={"shown": shown}, built=True,
              answers=("refused", "library_lock"))
           for word, shown in (("show", True), ("hide", False), ("default", None))]
    out.append(_e("set_crate_shown", "", "B", built=True, answers=("refused", "library_lock")))
    return out


def _favourite_entries() -> list[Entry]:
    """`library favourites add|remove|move`: the engine applies the edit to the list (`edit_favourites`, D26); the
    window's whole-list save `set_favourites` keeps a commandless row (`call set_favourites`). `--to N` says the place:
    `move` needs it, `add` may (one key then)."""
    examples = {"add": "library favourites add playlist:Hard_Bounce",
                "remove": "library favourites remove playlist:Hard_Bounce",
                "move": "library favourites move playlist:Hard_Bounce --to 1"}
    out = [_e("edit_favourites", f"library favourites {op}", "B", example,
              params={"keys": _positional("favourite", many=True),
                      **({"to": Arg("--to", type="int", required=op == "move", word="N")} if op != "remove" else {})},
              fixed={"op": op}, without=("to",) if op == "remove" else (), built=True,
              answers=("refused", "library_lock"))
           for op, example in examples.items()]
    out.append(_e("set_favourites", "", "B", built=True, answers=("refused", "library_lock")))
    return out


ENTRIES: tuple[Entry, ...] = (
    # --- reads of the library and the screens
    _e("library", "library list", "R", "library list --in all --search vatoz --quality lossless", params={
        "view": Arg("--in", type="str", resolve="collection"), "key": _derived("collection"),
        "query": Arg("--search"), "filter": Arg("--quality"), "sort": Arg("--sort")}, pages="rows", built=True),
    _e("track", "track show", "R", 'track show "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"', params={"track_id": TRACK}, built=True, locks={"rekordbox_r"}, answers=("changed",)),
    _e("todo", "todo list", "R", "todo list --group not_found,upgrade_ready --hidden", params={
        "filter": Arg("--group", many=True), "show_hidden": Arg("--hidden", type="bool")}, built=True, locks={"rekordbox_r"}),
    _e("todo", "upgrade list", "R", "upgrade list", params={"show_hidden": Arg("--hidden", type="bool")},
       fixed={"filter": "upgrade_ready"}, built=True, locks={"rekordbox_r"}),
    _e("todo", "missing list", "R", "missing list", params={"show_hidden": Arg("--hidden", type="bool")},
       fixed={"filter": "missing_file"}, built=True, locks={"rekordbox_r"}),
    _e("todo", "question list", "R", "question list", fixed={"filter": "same_song"}, without=("show_hidden",),
       built=True, locks={"rekordbox_r"}),
    _e("todo", "duplicate list", "R", "duplicate list", fixed={"filter": "duplicate"}, without=("show_hidden",),
       built=True, locks={"rekordbox_r"}),
    _e("todo", "check list", "R", "check list", params={"show_hidden": Arg("--hidden", type="bool")},
       fixed={"filter": "rekordbox_check"}, built=True, locks={"rekordbox_r"}),
    _e("sidebar", "library collections", "R", "library collections", built=True),
    _e("watched_folders", "folder list", "R", "folder list", built=True),
    _e("import_status", "import status", "R", "import status", built=True),
    _e("removal_preview", "", "R", params={"folder_id": _positional("folder", type="int")}, built=True),  # `folder remove --dry-run`
    _e("check_import_folder", "folder check", "R", "folder check /Music/Crate", built=True),
    _e("tidy_preview", "", "R", pages="rows", built=True),  # `tidy run --dry-run`
    _e("keep_preview", "", "R", cli_first=True, pages="moves", built=True),  # `duplicate keep --dry-run`
    _e("add_file_preview", "", "R", cli_first=True, built=True),  # `version add-file --dry-run`
    _e("reject_preview", "", "R", cli_first=True, built=True),  # `version reject --dry-run`
    _e("use_preview", "", "R", cli_first=True, built=True),  # `version use --dry-run`
    _e("move_batches", "", "R", built=True),  # the window's own list; `batch list` is `batches`
    _e("undo_preview", "", "R", params={"batch_id": _positional("moves", type="int")}, pages="rows",
       built=True),  # `batch undo moves:<n> --dry-run`
    _e("rekordbox_status", "rekordbox status", "R", "rekordbox status", built=True, locks={"rekordbox_r"}),
    _e("job_status", "", "R", built=True),  # the window's own job; `job list` / `job show` read the registry
    _e("job_events", "", "R", built=True),  # the window's follow; `job follow --jsonl` reads the same files
    _e("spectrum", "track spectrum", "R", 'track spectrum "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --which current', params={"track_id": TRACK}, built=True, answers=("changed", "refused")),
    _e("media_url", "", "dropped"),
    _e("dashboard", "", "R", built=True),  # the window's Dashboard; `status` carries it whole (design §5.2)
    _e("runs", "report list", "R", "report list --since 2026-11-01", params={"since": Arg("--since", resolve="since")},
       pages="runs", built=True, never=("config_invalid",)),
    _e("run", "report show", "R", "report show last", params={"run_id": _positional("report")}, built=True, answers=("refused",)),
    _e("open_report", "open report", "R", "open report last --print", params={
        "run_id": _positional("report_file"), "print_only": Arg("--print", type="bool")}, built=True, answers=("refused",), never=("config_invalid",)),
    _e("sync_preview", "sync plan", "R", "sync plan --search pegassi", params={"search": Arg("--search")}, built=True,
       locks={"rekordbox_r"}),  # the plan's Auto-upgrade count reads rekordbox's library, shared
    # --- sync and jobs
    _e("refresh", "sync read", "J", "sync read --detach", fixed={"auto": False}, built=True, locks={"scan"},
       answers=("library_lock", "sync_running", *SOURCE_ENDS)),  # a read that runs already, a sync that runs
    _e("stop_refresh", "", "J-control", built=True),  # `job stop` writes the job's stop file (cli/follow.py)
    _e("start_sync", "sync run", "J", "sync run --dry-run", params={"selected": _positional(None, many=True)},
       dry_run="sync_preview", built=True, locks={"library", "rekordbox_r", "rekordbox_w"}, partial=("failed",),
       answers=SOURCE_ENDS, never=("rekordbox_open",)),  # `not_set_up`: no read yet; the upgrades wait for rekordbox, the answer is `ok`
    _e("stop", "", "J-control", built=True),
    _e("stop_sign_in", "", "J-control", built=True),
    _e("never_download", "track never", "J", "track never t4", params={"track_ids": NEVER_TRACKS}, fixed={"never": True},
       built=True, locks={"library"}, partial=SWITCH_PARTIAL, answers=("changed",)),
    _e("never_download", "track download", "J", "track download t4", params={"track_ids": NEVER_TRACKS},
       fixed={"never": False}, built=True, locks={"library"}, partial=SWITCH_PARTIAL, answers=("changed",)),
    _e("hide", "track hide", "J", 'track hide "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"', params={"track_ids": TRACKS},
       fixed={"hidden": True}, built=True, locks={"library"}, partial=SWITCH_PARTIAL, answers=("changed",)),
    _e("hide", "track unhide", "J", 'track unhide "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"', params={"track_ids": TRACKS},
       fixed={"hidden": False}, built=True, locks={"library"}, partial=SWITCH_PARTIAL, answers=("changed",)),
    _e("setup_status", "setup status", "R", "setup status", built=True),
    _e("app_update", "app info", "R", "app info", built=True),
    _e("rescan_library", "library scan", "J", "library scan", built=True, locks={"library"}),
    _e("quit", "", "W"),
    _e("open_external", "open url", "R", "open url https://example.com --print", params={"print_only": Arg("--print", type="bool")}, built=True),
    _e("reveal", "open folder", "R", "open folder all --print", params={
        "rel_path": _positional("place"), "print_only": Arg("--print", type="bool")}, built=True, answers=("refused",)),
    _e("show_in_finder", "open file", "R", 'open file "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --print', params={"track_id": TRACK, "print_only": Arg("--print", type="bool")}, built=True, answers=("changed", "refused")),
    _e("select", "", "dropped"),
    # --- limits
    _e("limits", "limits show", "R", "limits show qobuz", params={"service": _positional()}, built=True, answers=("refused",)),
    _e("limits_what_if", "", "R", params={
        "service": _positional(), "limit": _positional(type="int")}, built=True, answers=("refused",)),  # `limits set --dry-run`
    _e("save_limits", "limits set", "J", "limits set qobuz 40 --dry-run", params={
        "service": _positional(), "limit": _positional(type="int"),
        "extra_today": Arg("--extra-today", type="int", word="N")}, dry_run="limits_what_if", built=True,
       locks={"library", "support"}, answers=("refused",)),
    _e("mark_warnings_seen", "limits seen", "J", "limits seen qobuz", params={"service": _positional()}, built=True,
       locks={"library", "support"}, answers=("refused",)),
    # --- playlists
    _e("playlists", "playlist list", "R", "playlist list", built=True),
    _e("add_playlist", "playlist check", "RJ", "playlist check https://soundcloud.com/someone/sets/a-set",
       params={"url": _positional()}, without=("lines",), built=True, answers=("sync_running",)),  # `lines`: the window's draft
    _e("preview_playlist_change", "", "R", fixed={"read_unread": False}, pages="tidy.rows", built=True),  # a dry run reads no network (T9)
    *_playlist_edits(),
    _e("set_read_liked_music", "settings set read-liked-music", "J", "settings set read-liked-music off",
       params={"on": _positional(type="bool")}, built=True, locks={"library", "support"},
       answers=("not_set_up", "refused", "config_invalid")),
    _e("add_liked_music", "playlist add-liked", "J", "playlist add-liked", built=True, locks={"library"},
       answers=("not_set_up", "setting_off", "exists")),
    _e("tidy_up", "tidy run", "J", "tidy run --all --dry-run",
       params={"moves": _positional("file_move", many=True), "every": Arg("--all", type="bool")},
       dry_run="tidy_preview", built=True, locks={"library"}, partial=MOVES_PARTIAL, answers=("refused",)),
    # --- logins and setup
    _e("downloads_view", "login list", "R", "login list", built=True, answers=("config_invalid",)),
    _e("find_logins", "login find", "R", "login find soundcloud", params={"service": _positional()}, built=True),
    _e("setup_account", "login use", "J", "login use youtube --browser chrome",
       params={"service": Arg(positional=True, word="youtube|soundcloud"), "browser": Arg("--browser")}, built=True,
       locks={"library", "support"}, answers=("refused", "browser_sign_in", "keychain", "full_disk_access", "config_invalid")),
    _e("setup_account", "login check", "J", "login check youtube",
       params={"service": Arg(positional=True, resolve="saved_browser", word="qobuz|youtube|soundcloud"),
               "browser": _derived("saved_browser"), "profile": _derived("saved_browser")}, built=True,
       locks={"library", "support"},
       answers=("not_set_up", "refused", "browser_sign_in", "keychain", "full_disk_access", "config_invalid")),
    _e("account_sign_in", "login sign-in", "J", "login sign-in soundcloud --browser chrome",
       params={"service": Arg(positional=True, word="youtube|soundcloud"), "browser": Arg("--browser")}, built=True,
       locks={"library", "support"}, answers=("refused", "failed", "sync_running", "browser_sign_in", "keychain", "full_disk_access",
                                                         "config_invalid")),
    _e("open_privacy_settings", "open privacy-settings", "R", "open privacy-settings --print", params={"print_only": Arg("--print", type="bool")},
       built=True),
    _e("setup_check_account", "", "dropped"),
    _e("setup_forget_account", "login sign-out", "J", "login sign-out youtube --yes",
       params={"service": Arg(positional=True, word="youtube|soundcloud|spotify")}, needs_yes=True, built=True,
       locks={"library", "support"}, answers=("config_invalid",)),
    _e("qobuz_check_login", "login check", "J", "login check qobuz", match={"service": "qobuz"}, built=True,
       locks={"library", "support"}, answers=("config_invalid", "not_set_up", "qobuz_login_failed", "offline", "sync_running")),
    _e("setup_qobuz_login", "login qobuz", "J", "login qobuz --email dj@example.com --password-stdin", params={
        "email": Arg("--email"), "password": Arg("--password-stdin", type="bool", resolve="stdin", secret=True)}, built=True,
       locks={"library", "support"}, answers=("refused", "qobuz_login_failed", "config_invalid")),
    _e("setup_skip_qobuz", "login skip", "J", "login skip qobuz", match={"service": "qobuz"}, built=True, locks={"library", "support"},
       answers=("config_invalid",)),
    _e("setup_save_client_id", "login spotify", "J", "login spotify --client-id 0123456789abcdef0123456789abcdef",
       params={"client_id": Arg("--client-id")}, built=True, locks={"support"}, answers=("refused",)),
    _e("setup_spotify_login", "login sign-in", "J", "login sign-in spotify", match={"service": "spotify"}, built=True,
       locks={"library", "support"}, answers=("not_set_up", "login_failed", "offline", "config_invalid", "refused")),
    _e("spotify_sign_out", "login sign-out", "J", "login sign-out spotify --yes", needs_yes=True, match={"service": "spotify"},
       built=True, locks={"support"}),
    _e("setup_skip_spotify", "login skip", "J", "login skip spotify", match={"service": "spotify"}, built=True,
       locks={"library", "support"}, answers=("config_invalid",)),
    _e("set_auto_upgrade", "settings set auto-upgrade", "J", "settings set auto-upgrade off",
       params={"on": _positional(type="bool")}, built=True, locks={"library", "support"}, answers=("refused", "config_invalid")),
    _e("sync_scope", "sync scope show", "R", "sync scope show", built=True),
    _e("set_sync_scope", "sync scope off", "J", "sync scope off kind:weekly", params={"off": _positional("scope_item", many=True)},
       fixed={"on": []}, built=True, locks={"library", "support"}, answers=("refused", "config_invalid")),
    _e("set_sync_scope", "sync scope on", "J", "sync scope on kind:weekly", params={"on": _positional("scope_item", many=True)},
       fixed={"off": []}, built=True, locks={"library", "support"}, answers=("refused", "config_invalid")),
    _e("setup_check_tools", "tools status", "R", "tools status", built=True),
    _e("update_tools", "tools update", "J", "tools update", built=True, locks={"support"},
       answers=("library_lock", "offline")),
    _e("rollback_tools", "tools rollback", "J", "tools rollback --yes", needs_yes=True, built=True, locks={"support"},
       answers=("library_lock", "refused")),
    _e("open_licenses", "open licences", "R", "open licences --print", params={"print_only": Arg("--print", type="bool")}, built=True, answers=("refused",)),
    *_favourite_entries(),
    *_crate_entries(),
    _e("pick_folder", "", "W"),
    _e("check_music_folder", "", "R", params={"path": _positional()}, built=True),  # `setup music --dry-run`
    _e("set_music_folder", "setup music", "B", "setup music /Music/Discjockey --dry-run", params={"path": _positional("local_path")},
       needs_yes=True, dry_run="check_music_folder", built=True, locks={"library", "support"}, answers=("refused",)),
    # the window's Try again on the missing-folder screen (it can bind the folder and start watchers and a playlists read,
    # which no read does); a command resolves the folder fresh every time, so `setup status` answers (design §5.2)
    _e("retry_music_folder", "", "W"),
    _e("setup_skip_import", "setup skip-import", "B", "setup skip-import", built=True, locks={"library", "support"},
       answers=("config_invalid",)),
    _e("add_watched_folder", "folder add", "J", "folder add /Music/Crate", params={"path": _positional()},
       dry_run="check_import_folder", built=True, locks={"library"}, answers=("refused",)),
    _e("start_import", "import run", "J", "import run", built=True, locks={"library"}),
    _e("remove_watched_folder", "folder remove", "J", "folder remove folder:/Music/Crate --dry-run",
       params={"folder_id": _positional("folder", type="int")}, needs_yes=True, dry_run="removal_preview", built=True,
       locks={"library"}),
    # --- questions, duplicates, AIFF, upgrades, rekordbox check
    _e("answer_same_song", "question answer", "J", "question answer same:t4~local:3 yes", params={
        "song_key": _positional("question"), "own_key": _derived("question"), "same": _positional("same_answer")},
       built=True, locks={"library"}, answers=("changed", "refused")),
    # `duplicate keep` is two entries: a file of the group stays (`keep_file`, first: the parser takes its words from it)
    # or, with `--all` (`SWITCHES`), every file stays (`keep_duplicates`); `keep_preview` is the `--dry-run` of both
    _e("keep_file", "duplicate keep", "J", "duplicate keep dup:3-4 file:3 --dry-run", params={
        "group_id": _positional("duplicate"), "file_id": _positional("file", type="int"),
        "paths": _derived("duplicate", "list")}, dry_run="keep_preview", built=True, locks={"library"},
       answers=("changed", "refused")),
    _e("keep_duplicates", "duplicate keep", "J", "duplicate keep dup:3-4 --all", params={
        "group_id": _positional("duplicate"), "paths": _derived("duplicate", "list")}, dry_run="keep_preview",
       built=True, locks={"library"}, answers=("changed", "refused")),
    # `aiff convert` is three entries of one command: `convert` (named or --rows songs), `make_aiff` (--all [--in C | --todo
    # cdj]: `ALL_METHOD` swaps it in) and the read that is its `--dry-run` (`aiff_plan`, which a worker runs: it may read
    # files). `aiff rename` is `rename` and its own `aiff_plan` (`only` rename). `help` shows one row for each command.
    _e("convert", "aiff convert", "J", 'aiff convert "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run',
       params={"track_ids": TRACKS, "origin": _derived("aiff_origin")}, dry_run="aiff_plan", built=True,
       locks={"library", "rekordbox_r", "rekordbox_w"}, partial=UPGRADE_PARTIAL, answers=("refused",)),
    _e("rename", "aiff rename", "J", 'aiff rename "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run',
       params={"track_ids": TRACKS}, dry_run="aiff_plan", built=True,
       locks={"library", "rekordbox_r", "rekordbox_w"}, partial=UPGRADE_PARTIAL, answers=("refused",)),
    _e("make_aiff", "aiff convert", "J", "aiff convert --all --in folder:Library/Hard_Bounce --dry-run", params=SCOPE,
       dry_run="aiff_plan", built=True, locks={"library", "rekordbox_r", "rekordbox_w"}, partial=UPGRADE_PARTIAL),
    _e("aiff_plan", "aiff convert", "RJ", "aiff convert --all --todo cdj --dry-run", params={**SCOPE, "only": _derived("aiff_only")},
       dry_run="aiff_plan", built=True, locks={"rekordbox_r"}),
    _e("aiff_plan", "aiff rename", "RJ", "aiff rename --all --dry-run", params=SCOPE, fixed={"only": "rename"},
       dry_run="aiff_plan", built=True, locks={"rekordbox_r"}),
    _e("batch_resume", "batch resume", "J", "batch resume aiff:1", params={"batch_id": _positional("aiff", type="int")},
       built=True, locks={"library", "rekordbox_w"}, partial=UPGRADE_PARTIAL, answers=("changed", "not_stopped")),
    _e("batch_undo", "batch undo", "J", "batch undo aiff:1 --dry-run", params={"batch_id": _positional("aiff", type="int")},
       needs_yes=True, dry_run="batch_undo_preview", built=True, locks={"library", "rekordbox_w"},
       partial=UNDO_PARTIAL, answers=("refused",)),
    _e("undo_moves", "batch undo", "J", "batch undo moves:1 --dry-run", params={"batch_id": _positional("moves", type="int")},
       needs_yes=True, dry_run="undo_preview", built=True, locks={"library"}, partial=MOVES_PARTIAL, answers=("refused",)),
    _e("undo_upgrade", "track undo", "J", 'track undo "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run', params={"track_ids": TRACKS}, needs_yes=True,
       dry_run="undo_upgrade_preview", built=True, locks={"library", "rekordbox_w"}, partial=UNDO_PARTIAL, answers=("refused",)),
    _e("upgrade", "upgrade apply", "J",
       "upgrade apply \"Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff\" --way same-track --dry-run",
       params={"track_ids": TRACKS, "mode": Arg("--way", resolve="upgrade_way")}, dry_run="upgrade_preview", built=True,
       locks={"library", "rekordbox_r", "rekordbox_w"}, partial=UPGRADE_PARTIAL, answers=("not_stopped",)),
    _e("upgrade", "upgrade discard", "J", 'upgrade discard "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run', params={"track_ids": TRACKS},
       fixed={"mode": "discard"}, without=("plan_id",), needs_yes=True, dry_run="upgrade_preview", built=True, locks={"library"},
       partial=UPGRADE_PARTIAL, answers=("not_stopped",)),
    _e("upgrade_all", "upgrade apply", "J", "upgrade apply --all --dry-run", built=True,
       locks={"library", "rekordbox_r", "rekordbox_w"}, partial=UPGRADE_PARTIAL, answers=("refused",)),
    _e("rekordbox_checked", "check done", "J", "check done --batch aiff:1",
       params={"track_ids": TRACKS, "batch_id": Arg("--batch", resolve="aiff")}, built=True, locks={"library"},
       partial=UPGRADE_PARTIAL, answers=("changed",)),
    # issue 43, 51: Download again / Don't want it for songs whose file is missing; `missing_files_preview` is their dry run
    # and has no command of its own
    _e("missing_files_preview", "", "R", built=True),
    _e("missing_files", "missing download", "J", "missing download --all --dry-run", params={"track_ids": TRACKS},
       fixed={"action": "download_again"}, dry_run="missing_files_preview", built=True, locks={"library"},
       partial=MISSING_PARTIAL, answers=("changed",)),
    _e("missing_files", "missing dont-want", "J", "missing dont-want --all --dry-run", params={"track_ids": TRACKS},
       fixed={"action": "dont_want"}, needs_yes=True, dry_run="missing_files_preview", built=True, locks={"library"},
       partial=MISSING_PARTIAL, answers=("changed",)),
    # issue 51: Move to Trash for songs whose file is there (its files go to the macOS Trash, never a permanent delete);
    # `move_to_trash_preview` is its dry run and has no command of its own. No `--all`: the window has no "trash all"
    # button (`ALL_OF` has no row), so the songs are named or chosen with `--rows`
    _e("move_to_trash_preview", "", "R", built=True, locks={"rekordbox_r"}),
    _e("move_to_trash", "track trash", "J", 'track trash "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run',
       params={"track_ids": TRACKS}, needs_yes=True, dry_run="move_to_trash_preview", built=True, locks={"library"},
       partial=("skipped",), answers=("changed", "refused")),
    _e("add_bought_file", "version add-file", "J", 'version add-file "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" "Downloads/Get Naughty (Extended).wav" --dry-run',
       params={"track_id": TRACK, "path": _positional("local_path")}, dry_run="add_file_preview", built=True,
       locks={"library"}, answers=("changed", "refused")),
    _e("search_candidates", "version search", "RJ",
       'version search "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"', params={"track_id": TRACK},
       built=True, answers=("sync_running", "changed")),
    _e("preview", "version preview", "RJ",
       'version preview "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" cand:youtube_music:Qx2Lr0vB7sE',
       params={"track_id": TRACK, "candidate": _positional("candidate", type="dict")}, built=True,
       answers=("sync_running", "changed")),
    _e("use_candidate", "version use", "J",
       'version use "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" cand:youtube_music:Qx2Lr0vB7sE --dry-run',
       params={"track_id": TRACK, "candidate": _positional("candidate", type="dict")}, dry_run="use_preview", built=True,
       locks={"library"}, answers=("sync_running", "changed", "refused")),
    _e("use_link", "version use", "J",
       'version use "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --link "https://music.youtube.com/watch?v=Qx2Lr0vB7sE" --dry-run',
       params={"track_id": TRACK, "url": Arg("--link")}, dry_run="use_preview", built=True, locks={"library"},
       answers=("sync_running", "changed", "refused")),
    _e("reject_current", "version reject", "J", 'version reject "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff" --dry-run', params={"track_id": TRACK},
       needs_yes=True, dry_run="reject_preview", built=True, locks={"library"}, answers=("changed", "refused")),
    # --- methods the command line needs and the window has not (their shapes belong to the group that builds them)
    _e("freshness", "", "R", cli_first=True, built=True),
    _e("resolve", "", "R", cli_first=True, built=True),
    _e("find_tracks", "track find", "R", "track find get naughty", params={
        "words": Arg(positional=True, many=True), "path": Arg("--path")}, cli_first=True, built=True),
    _e("rekordbox_preview", "rekordbox preview", "R",
       'rekordbox preview "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"',
       params={"track_id": _positional("track")}, cli_first=True, built=True, locks={"rekordbox_r"}),
    _e("batches", "batch list", "R", "batch list --since 2026-11-11", params={"since": Arg("--since", resolve="since")},
       cli_first=True, pages="batches", built=True),
    _e("history", "history", "R", "history --since 2026-11-01", params={"since": Arg("--since", resolve="since")},
       cli_first=True, pages="entries", built=True),
    _e("rekordbox_match", "rekordbox match", "R", "rekordbox match --in all", params={
        "view": Arg("--in", type="str", resolve="collection"), "key": _derived("collection")},
       cli_first=True, pages="entries", built=True, locks={"rekordbox_r"}),
    _e("library_superseded", "library superseded", "R", "library superseded", cli_first=True, pages="files", built=True,
       locks={"rekordbox_r"}, never=("config_invalid",)),
    _e("doctor", "doctor", "R", "doctor", cli_first=True, built=True, locks={"rekordbox_r"}),
    _e("status_view", "status", "R", "status --ready", params={"ready": Arg("--ready", type="bool")}, cli_first=True,
       built=True, locks={"rekordbox_r"}),
    _e("batch_detail", "batch show", "R", "batch show aiff:1", params={"batch": _positional("batch")}, cli_first=True,
       built=True),
    _e("select_listing", "", "R", cli_first=True, built=True, locks={"rekordbox_r"}),
    _e("upgrade_preview", "", "R", cli_first=True, built=True, locks={"rekordbox_r"}),
    _e("undo_upgrade_preview", "", "R", cli_first=True, built=True),
    _e("batch_undo_preview", "", "R", cli_first=True, built=True),
    _e("result_words", "", "R", cli_first=True, built=True),
    _e("fill_facts", "library facts", "J", "library facts --dry-run", cli_first=True, dry_run="facts_preview", built=True,
       locks={"library"}),
    _e("facts_preview", "", "R", cli_first=True, built=True),
    # `sync run --auto-upgrade-only` (`SWITCHES`) is the sync's last phase alone; `start_sync` is the whole sync
    _e("auto_upgrade_preview", "", "R", cli_first=True, built=True, locks={"rekordbox_r"}),
    _e("auto_upgrade_run", "sync run", "J", "sync run --auto-upgrade-only --dry-run", cli_first=True,
       dry_run="auto_upgrade_preview", built=True, locks={"library", "rekordbox_r", "rekordbox_w"},
       partial=AUTO_UPGRADE_PARTIAL, never=("rekordbox_open",)),
    _e("settings_view", "settings show", "R", "settings show", cli_first=True, built=True, answers=("config_invalid",)),
    _e("rekordbox_backups", "rekordbox backups", "R", "rekordbox backups", cli_first=True, built=True, never=("config_invalid",)),
    _e("rekordbox_restore", "rekordbox restore", "J", "rekordbox restore 20261110T090001Z --dry-run", cli_first=True,
       needs_yes=True, dry_run="rekordbox_restore_preview", built=True, locks={"library", "rekordbox_w"}, answers=("refused",)),
    _e("rekordbox_restore_preview", "", "R", cli_first=True, built=True, locks={"rekordbox_r"}),
)

def by_method(method: str) -> list[Entry]:
    return [e for e in ENTRIES if e.method == method]


# The arguments no file may keep (a password), `method -> names`: every `Arg(secret=True)` of ENTRIES. A job's `state.json`
# holds its arguments, so every writer of one (the window's `Jobs`, the terminal's `call.start_job`) takes them through
# `public_args`.
SECRET_PARAMS: dict[str, frozenset[str]] = {}
for _entry in ENTRIES:
    if _secret := frozenset(name for name, arg in _entry.params.items() if arg.secret):
        SECRET_PARAMS[_entry.method] = SECRET_PARAMS.get(_entry.method, frozenset()) | _secret


def public_args(method: str | None, args: Mapping[str, object]) -> dict:
    """`args` without the arguments of `method` that are secret (`SECRET_PARAMS`): what may be written to a job's files."""
    secret = SECRET_PARAMS.get(method or "", frozenset())
    return {name: value for name, value in args.items() if name not in secret}


def holds_library(state: Mapping) -> bool:
    """Whether the job `state` (a registry `state.json`) holds the library lock: its own `library_lock` when it says (the
    window's jobs and the terminal's both write it), else the catalogue's `locks` column of its method (a record from
    before the field, or one a test wrote)."""
    if state.get("library_lock") is not None:
        return bool(state["library_lock"])
    return any("library" in e.locks for e in by_method(state.get("method") or ""))


def typed_dict_of(annotation: object) -> type | None:
    """The TypedDict an annotation names, else None. A class is itself; an annotation is a string here (`api.py` has
    `from __future__ import annotations`), read as its first `|` part after the last `.` (`"PlaylistOp | None"`,
    `"shapes.PlaylistOp"`) looked up in `shapes.SHAPES`. Nothing is evaluated and no name of `api.py` is imported."""
    if isinstance(annotation, type) and typing.is_typeddict(annotation):
        return annotation
    if isinstance(annotation, str):
        found = shapes.SHAPES.get(annotation.split("|")[0].strip().rsplit(".", 1)[-1])
        if isinstance(found, type) and typing.is_typeddict(found):
            return found
    return None


def typed_dict_keys(annotation: object) -> frozenset[str]:
    """The keys of the TypedDict an annotation names (`typed_dict_of`), else empty. `__required_keys__` and
    `__optional_keys__` need no annotation evaluated, and a functional TypedDict (`SaveFiles`) has them too."""
    found = typed_dict_of(annotation)
    return frozenset(found.__required_keys__ | found.__optional_keys__) if found else frozenset()


def _type_of(annotation: object) -> str:
    """`str`, `int`, `bool`, `list` or `dict` from a parameter's annotation (a string here: `from __future__`); a
    TypedDict is a `dict`."""
    if typed_dict_of(annotation):
        return "dict"
    text = annotation if isinstance(annotation, str) else getattr(annotation, "__name__", str(annotation))
    head = text.replace("typing.", "").split("|")[0].strip()
    for name in ("bool", "int", "list", "dict", "float"):
        if head.startswith(name):
            return name
    return "str"


def generated_arg(name: str, parameter: inspect.Parameter) -> Arg:
    """The word a parameter gets when its entry says nothing (see the module docstring)."""
    type_ = _type_of(parameter.annotation)
    resolve = "track" if name in ("track_id", "track_ids") else None
    if type_ == "dict":
        return Arg(type="dict", resolve=resolve)  # an entry names how a dict is built; None here fails T1
    if type_ == "list":
        return Arg(positional=True, type="list", many=True, resolve=resolve)
    if parameter.default is inspect.Parameter.empty:
        return Arg(positional=True, type=type_, resolve=resolve)
    word = "if-rev" if name == "expect" else name[:-3] if name.endswith("_id") and len(name) > 3 else name
    return Arg(flag="--" + word.replace("_", "-"), type=type_, resolve=resolve)


def head_of(name: str) -> str:
    """The parameter a name belongs to: `op` for `op.playlist`, the name itself when it has no key."""
    return name.partition(".")[0]


def key_of(name: str) -> str:
    """The key part of a dotted name (`playlist` of `op.playlist`), the name itself when it has none."""
    return name.partition(".")[2] or name


def effective_params(entry: Entry, signature: inspect.Signature) -> dict[str, Arg]:
    """Every parameter of the method (`signature` without `self`) except those the entry fixes or leaves out, with its word: the
    entry's own where it names one, else the generated one. A TypedDict parameter that the entry names through dotted
    keys (in `params` or `fixed`) is never itself here: at its place in the signature come the entry's dotted `params`
    keys, in the entry's order, under their dotted names (`op.playlist`). One without dotted keys keeps its
    `generated_arg` (`Arg(type="dict")`: an entry with no command may have it, `call --args` sends the dict whole).
    Dotted `fixed` keys are not words. A parameter in `entry.without` has no word either."""
    keyed = {head_of(name) for name in (*entry.params, *entry.fixed) if "." in name}
    out = {}
    for name, parameter in signature.parameters.items():
        if name == "self" or name in entry.fixed or name in entry.without:
            continue
        if name in keyed and typed_dict_of(parameter.annotation):
            out.update({key: arg for key, arg in entry.params.items() if head_of(key) == name and "." in key})
        else:
            out[name] = entry.params.get(name) or generated_arg(name, parameter)
    return out


def required(name: str, arg: Arg, signature: inspect.Signature) -> bool:
    """Whether the command cannot run without this argument: `arg.required`, or a plain name whose parameter has no
    default, or a dotted name (a key of a dict parameter, which has no default of its own) that is a positional taking
    one word."""
    if arg.required:
        return True
    if "." in name:
        return arg.positional and not arg.many
    return signature.parameters[name].default is inspect.Parameter.empty

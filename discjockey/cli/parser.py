"""The parser, generated from the catalogue (issue 39, design §2.2): one command per built entry of
`discjockey.hub.catalog.ENTRIES`, its flags made from the `HubApi` method's signature (`catalog.effective_params`),
plus `call`. Global flags stand anywhere on the line and are read once (`split_globals`); a flag a command does not
take is a usage error, never ignored. Every line is read here: the old command line (`setup`) is gone, `MOVED` says where
its words went. The command line's own words (`help`,
`where`, `app open`, `app install-command`, `call`) are parsed here too but run no entry.

`--sandbox` is not offered; `--if-version` (the playlist writes') and `--if-rev` (the single-song writes') are the
version checks a dry run refuses (`GUARD_FLAGS`). `--jsonl`, `--wait`,
`--detach` and `--wait-busy` are read here; only job commands take them, a command that answers at once refuses them (`call.refuse_job_flags`)."""
from __future__ import annotations

import argparse
import inspect
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from .. import words as engine_words
from ..accounts import SITE_NAMES
from ..hub import catalog, ids
from ..hub.api import RESOLVE_WORDS, CliApi
from ..hub.catalog import HOUSEKEEPING, Entry
from .render.generic import DEFAULT_LIMIT

# What a line with flags and no command word says (it was the bare sync: `--dry-run`, `--yes`, `--limit N`, `--extra N`,
# `--verbose`): the sync is a command now. `--extra N` was today's extra downloads: `limits set` takes them now
SYNC_MOVED_WORDS = ("The sync is a command now: say `sync run` (`sync run --dry-run` to look first, `--how-many N` for "
                    "at most N downloads). `--extra N` is now `limits set qobuz <n> --extra-today N`.")
# Old words that are gone: what the usage error tells a person (or an agent) who still types one

class Moved(NamedTuple):
    """A word that is gone: `text` says where it went (design §12). `run` is the one command line (the words after the
    program's path) that replaces it when it runs as it stands, with `why`: the answer's `next` carries it. A word
    whose replacement needs an argument or says several ways has none."""
    text: str
    run: str | None = None
    why: str = ""


MOVED = {
    ("upgrades",): Moved("`upgrades` is not a command any more: say `upgrade …` (`upgrade list`, `upgrade apply`, "
                         "`upgrade discard`)."),
    ("upgrade", "undo"): Moved("`upgrade undo` is not a command any more: say `track undo`."),
    ("rekordbox", "checked"): Moved("`rekordbox checked` is not a command any more: say `check done`."),
    ("convert",): Moved("`convert` is not a command any more: say `aiff convert …` (`--all --in <collection>` is Make "
                        "all lossless files AIFF, `--all --todo cdj` is Convert all)."),
    ("settings", "auto-upgrade"): Moved("`settings auto-upgrade` is not a command any more: say `settings set "
                                        "auto-upgrade on|off` (`settings show` says which it is now)."),
    ("update",): Moved("`update` is not a command any more: say `tools update` (`tools status` says which yt-dlp you "
                       "have; `tools rollback --yes` goes back one step).", "tools update", "what `update` was"),
    ("setup",): Moved("`setup` is not a command any more: `setup status` says what is set up and what is left, `login …` "
                      "signs in (`login list` shows every login), and `setup music <folder>` chooses the music folder.",
                      "setup status", "what is set up and what is left"),
    ("missing", "remove"): Moved("`missing remove` is not a command any more: say `missing dont-want …` (Don't want it "
                                 "forgets the song; a playlist song is never downloaded again)."),
    ("rename",): Moved("`rename` is not a command any more: say `aiff rename …` (`--all [--in <collection>]` is every "
                       "clean AIFF whose name isn't clean)."),
}
GLOBAL_BOOL = {"--json": "json", "--jsonl": "jsonl", "--detach": "detach", "--verbose": "verbose",
               "--no-color": "no_color"}
GLOBAL_VALUE = {"--wait": "wait", "--wait-busy": "wait_busy"}
CALL = ("call",)
HELP, WHERE, APP_OPEN, APP_INSTALL = ("help",), ("where",), ("app", "open"), ("app", "install-command")
# The command line's own words (`catalog.HOUSEKEEPING`): they run no catalogue entry (`housekeeping.py`; the `job`
# words are the job client's, `follow.py`).
JOB_LIST, JOB_SHOW, JOB_FOLLOW, JOB_WAIT, JOB_STOP = (("job", w) for w in ("list", "show", "follow", "wait", "stop"))
JOB_WORDS = (JOB_LIST, JOB_SHOW, JOB_FOLLOW, JOB_WAIT, JOB_STOP)
# what the `job` words take, by the name it gets in `Parsed.args`: a positional job id (flag None: `job:…` or `current`)
# and their own switches
JOB_ARGS = {JOB_LIST: {"all": "--all"}, JOB_SHOW: {"job": None, "log": "--log"},
            JOB_FOLLOW: {"job": None, "from_end": "--from-end"}, JOB_WAIT: {"job": None},
            JOB_STOP: {"job": None, "now": "--now"}}


SELECTION_WORDS = "Say which songs: their ids, `-` (ids on standard input), --all or --rows."
BATCH_SELECTION_WORDS = "Say which songs: their ids, `-` (ids on standard input), --all, --rows or --batch <aiff:n>."


def _selection_words(batchable: bool) -> str:
    """What a write on songs says when none were named (`--batch` too where the command takes a batch's songs)."""
    return BATCH_SELECTION_WORDS if batchable else SELECTION_WORDS


class UsageError(Exception):
    """The line is not right (`bad_args`, exit 2): `reason` is `usage` or `conflicting_flags`."""

    def __init__(self, message: str, reason: str = "usage", next_lines: Sequence[tuple[str, str]] = ()):
        super().__init__(message)
        self.message = message
        self.reason = reason
        self.next_lines = list(next_lines)  # (the command words after the program's path, why): the answer's `next`


@dataclass
class Flags:
    """The global flags, and the per-command ones the runner reads (`--dry-run`, `--yes`, `--limit`, `--offset`)."""
    json: bool = False
    jsonl: bool = False
    wait: float | None = None
    detach: bool = False
    wait_busy: float | None = None
    verbose: bool = False
    no_color: bool = False
    dry_run: bool = False
    yes: bool = False
    limit: int = DEFAULT_LIMIT
    offset: int = 0
    paged: bool = False  # --limit or --offset was given: a real run of a write refuses them (they page a dry run's list)
    all: bool = False  # the selection forms of a bulk write (design §7.3): --all, --rows with --in / --todo / --search / --quality
    rows: bool = False
    where: str | None = None
    todo: str | None = None
    search: str | None = None
    quality: str | None = None
    switch: bool = False  # the command's switch (`catalog.SWITCHES`) was given: `sync run --auto-upgrade-only`, `duplicate keep --all`


@dataclass
class Parsed:
    """One line understood. `entries` are the built entries of the command (empty for `call`); `args` the values the
    person gave, by the method's parameter names (for `call`: `method`, `args_text`, `password_stdin`). `missing`: the
    usage error of a song, id or flag the line leaves out, held back instead of raised when the line has `--plan`, so the
    plan is judged first (`call.run`: a plan of another command is the answer whatever else is missing)."""
    command: tuple[str, ...]
    entries: list[Entry]
    args: dict
    flags: Flags
    words: list[str] = field(default_factory=list)
    missing: UsageError | None = None


def split_globals(argv: list[str]) -> tuple[Flags, list[str]]:
    """The global flags wherever they stand, and the line without them."""
    flags, rest = Flags(), []
    i = 0
    while i < len(argv):
        token = argv[i]
        name, eq, inline = token.partition("=")
        if token in GLOBAL_BOOL:
            setattr(flags, GLOBAL_BOOL[token], True)
        elif name in GLOBAL_VALUE:
            if eq:
                text = inline
            elif i + 1 < len(argv):
                i += 1
                text = argv[i]
            else:
                raise UsageError(f"{name} needs a number of seconds.")
            try:
                seconds = float(text)
            except ValueError:
                raise UsageError(f"{name} needs a number of seconds, not {text!r}.") from None
            if seconds < 0:
                raise UsageError(f"{name} cannot be negative.")
            setattr(flags, GLOBAL_VALUE[name], seconds)
        else:
            rest.append(token)
        i += 1
    if flags.json and flags.jsonl:
        raise UsageError("--json and --jsonl say opposite things: choose one.", "conflicting_flags")
    if flags.detach and flags.wait is not None:
        raise UsageError("--detach and --wait say opposite things: choose one.", "conflicting_flags")
    return flags, rest


def built() -> list[Entry]:
    """The entries whose command is built: the parser and `help --json` offer exactly these."""
    return [e for e in catalog.ENTRIES if e.command and not e.planned and e.kind not in ("W", "dropped")]


def commands() -> dict[tuple[str, ...], list[Entry]]:
    out: dict[tuple[str, ...], list[Entry]] = {}
    for e in built():
        out.setdefault(e.command, []).append(e)
    return out


def words_of(argv: list[str]) -> list[str]:
    """The command words at the front of `argv` (global flags skipped): they stop at the first other flag."""
    words, i = [], 0
    while i < len(argv):
        token = argv[i]
        name = token.partition("=")[0]
        if token in GLOBAL_BOOL:
            i += 1
        elif name in GLOBAL_VALUE:
            i += 1 if "=" in token else 2
        elif token.startswith("-"):
            return words
        else:
            words.append(token)
            i += 1
    return words


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        raise UsageError(message)


def signature_of(method: str) -> inspect.Signature:
    return inspect.signature(getattr(CliApi, method).__wrapped__)


def parameters_of(method: str) -> dict[str, inspect.Parameter]:
    """The method's parameters by name, without `self`."""
    return {n: p for n, p in signature_of(method).parameters.items() if n != "self"}


def _option_type(arg: catalog.Arg):
    return {"int": int, "float": float}.get(arg.type, str)


SWITCH_ALONE_WORDS = ("--auto-upgrade-only runs only the sync's last phase: it takes no action ids and no --how-many.")
KEEP_ALL_WORDS = "--all keeps every file of the group: say it without a file."
LINK_WORDS = "--link is the version itself: say an id from version search or a link, not both."
SWITCH_WORDS = {"sync run": SWITCH_ALONE_WORDS, "duplicate keep": KEEP_ALL_WORDS, "version use": LINK_WORDS}  # what a line that gives a switch a word its entry doesn't take hears
# What a missing positional is asked for where the generic "Say which <name>" is not enough: (command, parameter) -> words
MISSING_WORDS = {
    ("question answer", "song_key"): "Say which question: same:ID (question list shows them).",
    ("question answer", "same"): "Say yes (it is the same song) or no (keep them apart).",
    ("duplicate keep", "group_id"): "Say which group: dup:IDS (duplicate list shows them).",
    ("duplicate keep", "file_id"): "Say which file stays (file:N), or --all to keep every file.",
    ("version add-file", "path"): "Say which file: its path, from the folder you are in or from /.",
    ("version use", "candidate"): "Say which version: an id version search lists (cand:SOURCE:ID), or --link with a link to it.",
    ("version preview", "candidate"): "Say which version: an id version search lists (cand:SOURCE:ID).",
}
# The command a missing word of a `login` command is answered with: (command, parameter) -> the line to run, `{service}` the
# typed service word (its `why` is `words.LOGIN_FIND_WHY` with the site's name)
MISSING_NEXT = {
    ("login use", "browser"): "login find {service}",
    ("login sign-in", "browser"): "login find {service}",
}
SYNC_DRY_RUN_WORDS = ("sync run --dry-run shows the whole plan, as sync plan does; its presets say what each --how-many "
                      "would run. Say it without action ids, --plan or --how-many.")


IF_VERSION_ON_DRY_RUN = ("--if-version guards a change, and a dry run changes nothing: leave it out. The dry run's Next: "
                         "lines give the command that makes the change, with its version.")
IF_REV_ON_DRY_RUN = ("--if-rev guards a change, and a dry run changes nothing: leave it out. The dry run's rev is the "
                     "one to give the change.")
# the flags that guard a change against what it was read from -> what a dry run that is given one says (it changes nothing)
GUARD_FLAGS = {"--if-version": IF_VERSION_ON_DRY_RUN, "--if-rev": IF_REV_ON_DRY_RUN}
PLAN_ON_DRY_RUN = ("--plan runs the plan a dry run made, and a dry run changes nothing: leave --plan out.")
PAGING_ON_RUN = "--limit and --offset page the list of a --dry-run: say --dry-run, or leave them out."

SELECTION_FLAGS = {"--rows": ("rows", True, None), "--in": ("where", False, "COLLECTION"),
                   "--todo": ("todo", False, "GROUP"), "--search": ("search", False, "WORDS"),
                   "--quality": ("quality", False, "QUALITY")}  # flag -> (Flags field, switch?, the value's word in `help`)
VALUE_FLAGS = {"--limit": "N", "--offset": "N"}  # the flags of a read that take a number (value word)


SYNC_RUN_FORMS = {"selected": "action", "how_many": "how_many"}  # parameter -> key of `ids.FORMS`


def form_of(name: str, arg: catalog.Arg, command: tuple[str, ...] = ()) -> str:
    """What a person types for this argument (or for a flag's value), as `help` and the usage errors write it: the
    `--way` words, the id kind's form (`ids.FORMS`), `plan:ID` for a plan, `on|off` for a switch word, the word the
    catalog gave it (`Arg.word`: `N` for a count), else the parameter's name. The positional of a command that dispatches by id kind (`catalog.BY_ID_KIND`) takes every form
    the command has (`aiff:N|moves:N`), not the one of the entry that happens to be its primary. A key of a dict
    parameter (`op.playlist`) is read as its key (`PLAYLIST`). The service word of a command whose rows name their service
    (`catalog.Entry.match`) takes every word its rows pick by (`login sign-in`: `youtube|soundcloud|spotify`)."""
    if command and name == catalog.match_key(command):
        return "|".join(catalog.match_words(command))
    if arg.word:
        return arg.word
    name = catalog.key_of(name)
    if (by_kind := catalog.BY_ID_KIND.get(" ".join(command))) and by_kind[0] == name:
        return ids.FORMS[by_kind[1]]
    kind = arg.resolve.split(":")[0] if arg.resolve else None
    if arg.resolve in RESOLVE_WORDS:
        return RESOLVE_WORDS[arg.resolve]
    if kind in ids.FORMS:
        return ids.FORMS[kind]
    if name == "plan_id":
        return ids.FORMS["plan"]
    if name in SYNC_RUN_FORMS:  # `sync run`'s action ids and its `--how-many` amount
        return ids.FORMS[SYNC_RUN_FORMS[name]]
    return "on|off" if arg.type == "bool" else name.upper()


def selects(entry: Entry) -> bool:
    """Whether a command takes the selection forms (design §7.3): a write whose method works on a list of songs
    (`track_ids`). They stand beside its own words, so `<ids>`, `-`, `--all` and `--rows` are the four ways to say
    which songs."""
    return entry.kind != "R" and "track_ids" in parameters_of(entry.method)


def _selection_flags(entries: list[Entry], taken: Collection[str]) -> list[str]:
    """The selection flags of a command: `--rows` and its narrowing words always, `--all` only where the catalogue names
    the verb's own "all" (`catalog.ALL_OF`) and the method has no `--all` of its own."""
    if not any(selects(e) for e in entries):
        return []
    command = " ".join(entries[0].command)
    flags = [f for f in SELECTION_FLAGS if f not in taken]
    has_all = command in catalog.ALL_OF or command in catalog.ALL_METHOD
    return (["--all"] if has_all and "--all" not in taken else []) + flags


def extra_flags(entries: list[Entry], taken: Collection[str] = ()) -> list[str]:
    """The flags a command has beside its method's own: the selection words of a bulk write, `--dry-run` when an entry
    answers it, `--yes` when an entry needs it, `--limit` and `--offset` on a command with a read entry or an entry whose
    dry run pages (`catalog.dry_pages`: `tidy run`, `batch undo`, each `playlist <op>`), unless the method's own flags took
    the word. The parser and `help --json` both read this."""
    flags = _selection_flags(entries, taken)
    if (switch := catalog.SWITCHES.get(" ".join(entries[0].command))) is not None:
        flags.append(switch[0])
    if any(e.dry_run for e in entries):
        flags.append("--dry-run")
    if any(e.needs_yes for e in entries):
        flags.append("--yes")
    if any(e.kind in ("R", "RJ") or catalog.dry_pages(e) for e in entries):  # a command pages what it prints: a read's rows, a dry run's list
        flags += [f"--{word}" for word in ("limit", "offset") if f"--{word}" not in taken]
    return flags


def _switch(text: str) -> bool:
    """A positional switch (`settings set auto-upgrade on|off`): the word `on` or `off` as the bool the method takes."""
    word = text.strip().lower()
    if word not in ("on", "off"):
        raise argparse.ArgumentTypeError(f"say on or off, not {text}")
    return word == "on"


NOT_BUILT = "{command} is not built yet."
MATCH_WORDS = "{command} takes {values}, not {given}."
NOT_TAKEN = "{command} {word} does not take {flag}. `help {command}` lists what each service takes."


def _said(words: Sequence[str]) -> str:
    """`youtube, soundcloud or spotify`: a list of words as a sentence says it."""
    return f"{', '.join(words[:-1])} or {words[-1]}" if len(words) > 1 else words[0]


def matched_entry(command: tuple[str, ...], given: str) -> Entry:
    """The row of a `login` command that the service word `given` picks (`catalog.match_row`): `login skip qobuz` runs
    `setup_skip_qobuz`. A word the command does not take is `UsageError` with the words it takes; a row that is not
    built yet is "<command> <word> is not built yet." (before any flag of another row is asked for)."""
    row = catalog.match_row(command, given)
    name = " ".join(command)
    if row is None:
        raise UsageError(MATCH_WORDS.format(command=name, values=_said(catalog.match_words(command)), given=given))
    if row.planned:
        raise UsageError(NOT_BUILT.format(command=f"{name} {given}"))
    return row


def words_of_entry(row: Entry, entries: list[Entry]) -> dict[str, catalog.Arg]:
    """The words a line for `row` (one entry of a command whose entries are `entries`) has: the row's own, and the service
    word of a command whose `match` rows have none of their own (`catalog.match_params`; its `login skip` takes `service`)."""
    return {**catalog.effective_params(row, signature_of(row.method)),
            **catalog.match_params(entries, signature_of(catalog.primary(entries).method))}


def _add_arguments(leaf: argparse.ArgumentParser, entries: list[Entry]) -> None:
    """Adds the words of one command's entry (the primary's, and the service word of a command that has `match` rows) to its parser. A switch (`catalog.SWITCHES`) is a bare flag
    (`dest="_switch"`), except where its flag is also a flag of its entry's parameters (`version use --link URL`):
    then it takes that parameter's value (`catalog.switch_value`)."""
    primary = catalog.primary(entries)
    taken = set()
    for name, arg in words_of_entry(primary, entries).items():
        if arg.positional:  # never an argparse-required positional: `parse` says what is missing, in the command line's words
            leaf.add_argument(name, nargs="*" if arg.many else "?", metavar=catalog.key_of(name).upper(),
                              default=argparse.SUPPRESS, **({"type": _switch} if arg.type == "bool" else {}))
        elif arg.flag:
            taken.add(arg.flag)
            if arg.type == "bool":
                leaf.add_argument(arg.flag, dest=name, action="store_true", default=argparse.SUPPRESS)
            else:
                leaf.add_argument(arg.flag, dest=name, type=_option_type(arg), default=argparse.SUPPRESS,
                                  action="append" if arg.many else "store")
    command = " ".join(primary.command)
    own_switch = catalog.SWITCHES.get(command)  # this command's own: `upgrade apply --all` stays the selection
    for flag in extra_flags(entries, taken):
        if own_switch is not None and flag == own_switch[0]:
            if (value := catalog.switch_value(command)) is not None:  # `version use --link URL`: the switch carries the entry's parameter
                entry = next(e for e in entries if e.method == own_switch[1])
                leaf.add_argument(flag, dest=value, type=_option_type(entry.params[value]), default=argparse.SUPPRESS,
                                  metavar=catalog.key_of(value).upper())
            else:
                leaf.add_argument(flag, dest="_switch", action="store_true", default=argparse.SUPPRESS)
        elif flag == "--all":
            leaf.add_argument(flag, dest="_sel_all", action="store_true", default=argparse.SUPPRESS)
        elif flag in SELECTION_FLAGS:
            field_name, switch, _ = SELECTION_FLAGS[flag]
            leaf.add_argument(flag, dest=f"_sel_{field_name}", action="store_true" if switch else "store",
                              default=argparse.SUPPRESS)
        elif flag in ("--dry-run", "--yes"):
            leaf.add_argument(flag, dest=f"_{flag[2:].replace('-', '_')}", action="store_true", default=argparse.SUPPRESS)
        else:
            leaf.add_argument(flag, dest=f"_{flag[2:]}", type=int, default=argparse.SUPPRESS)


def build() -> _Parser:
    """The parser of every built command and of `call`."""
    root = _Parser(prog="discjockey", add_help=False, allow_abbrev=False)
    nouns = root.add_subparsers(dest="_noun", parser_class=_Parser, required=True)
    nodes: dict[tuple[str, ...], argparse.ArgumentParser] = {}
    levels: dict[tuple[str, ...], argparse._SubParsersAction] = {(): nouns}
    own = {cmd: [] for cmd in HOUSEKEEPING if cmd != CALL}
    for cmd, entries in {**commands(), **own}.items():
        for depth in range(1, len(cmd)):
            path = cmd[:depth]
            if path not in nodes:
                nodes[path] = levels[path[:-1]].add_parser(path[-1], add_help=False, allow_abbrev=False)
                levels[path] = nodes[path].add_subparsers(dest=f"_word{depth}", parser_class=_Parser, required=True)
        leaf = levels[cmd[:-1]].add_parser(cmd[-1], add_help=False, allow_abbrev=False)
        if entries:
            _add_arguments(leaf, entries)
        elif cmd == HELP:
            leaf.add_argument("topic", nargs="*", metavar="WORD", default=argparse.SUPPRESS)
        elif cmd == APP_INSTALL:
            leaf.add_argument("--dir", dest="dir", metavar="PATH", default=argparse.SUPPRESS)
            leaf.add_argument("--dry-run", dest="_dry_run", action="store_true", default=argparse.SUPPRESS)
        elif cmd in JOB_ARGS:
            for name, flag in JOB_ARGS[cmd].items():
                if flag is None:
                    leaf.add_argument(name, nargs="?", metavar=name.upper(), default=argparse.SUPPRESS)
                else:
                    leaf.add_argument(flag, dest=name, action="store_true", default=argparse.SUPPRESS)
        leaf.set_defaults(_command=cmd)
    call = nouns.add_parser(CALL[0], add_help=False, allow_abbrev=False)
    call.add_argument("method", nargs="?", default=None)
    call.add_argument("--args", dest="args_text", default=None, metavar="JSON|-")
    call.add_argument("--password-stdin", dest="password_stdin", action="store_true")
    call.add_argument("--dry-run", dest="_dry_run", action="store_true", default=argparse.SUPPRESS)
    call.add_argument("--yes", dest="_yes", action="store_true", default=argparse.SUPPRESS)
    call.set_defaults(_command=CALL)
    return root


def _check_words(words: list[str]) -> None:
    """A friendly usage error for a word that is not a command (argparse's own would list its internals)."""
    known = [*commands(), *HOUSEKEEPING]
    if not any(tuple(words[:len(c)]) == c for c in known):  # a built command (`setup status`) never meets a moved word (`setup`)
        for old, moved in MOVED.items():
            if tuple(words[:len(old)]) == old:
                raise UsageError(moved.text, next_lines=[(moved.run, moved.why)] if moved.run else ())
    nouns = sorted({c[0] for c in known})
    if words[0] not in nouns:
        raise UsageError(f"{words[0]} is not a command. The commands so far: {', '.join(nouns)}.")
    verbs = sorted({" ".join(c[1:2]) for c in known if c[0] == words[0]} - {""})
    if (words[0],) not in known and (len(words) < 2 or words[1] not in verbs):
        raise UsageError(f"Say what to do with {words[0]}: {', '.join(verbs)}.")


def _what(name: str) -> str:
    """`batch_id` as the word a person says: `batch`; `track_ids` as `track`; `client_id` as `client`; `op.playlist`
    (a key of a dict parameter) as `playlist`."""
    name = catalog.key_of(name)
    for tail in ("_ids", "_id"):
        if name.endswith(tail):
            name = name[:-len(tail)]
    return name.replace("_", " ")


def _takes_secret(command: str) -> bool:
    """Whether `command` is `call` or an entry whose method has a secret argument (a password): its usage errors never
    repeat what was typed, which may be that secret."""
    if command == "call":
        return True
    return any(e.method in catalog.SECRET_PARAMS for e in commands().get(tuple(command.split()), ()))


def _with_values(extras: str, rest: list[str]) -> str:
    """argparse's list of unrecognised words with the number a `--limit`/`--offset` was typed with put back: argparse
    hands that number to a positional of the command when it can, so it is missing from the list (`--limit 5` would
    read `--limit`)."""
    tokens = extras.split()
    out = []
    for i, token in enumerate(tokens):
        out.append(token)
        at = rest.index(token) if token in VALUE_FLAGS and token in rest else None
        if at is not None and at + 1 < len(rest) and not rest[at + 1].startswith("-") and tokens[i + 1:i + 2] != [rest[at + 1]]:
            out.append(rest[at + 1])
    return " ".join(out)


def _typed_email(rest: list[str]) -> str | None:
    """The address a line gave `--email` (`--email A` or `--email=A`), if it is one (it has an `@`): the only word of a line
    with a password mistake that is kept. Anything else may be the password typed in the wrong place."""
    for i, word in enumerate(rest):
        value = word[len("--email="):] if word.startswith("--email=") else rest[i + 1] if word == "--email" and i + 1 < len(rest) else None
        if value is not None and "@" in value.strip("@") and not value.startswith("-"):
            return value
    return None


def _secret_next(command: str, rest: list[str]) -> list[tuple[str, str]]:
    """The line that runs what a line with a password on it meant (design §4.3: every refusal carries `next`): `login qobuz`
    with the typed address and `--password-stdin`. Never a word of the password. `call` has none."""
    if command != "login qobuz":
        return []
    line = CliApi._qobuz_login_next(_typed_email(rest))
    return [(line["run"], line["why"])]


def _usage_words(words: list[str], e: UsageError, rest: list[str]) -> UsageError:
    """argparse's sentence as the command line's own (the root parser's `prog` names no command, so the words are made
    here, where the line's words (`words`) and the whole line (`rest`) are known). A command that takes a secret answers
    a word it did not take, or a value given to a flag with none, in words that do not repeat the text (`SECRET_NOT_ON_LINE`). Any other message stays as it is."""
    command = max((" ".join(c) for c in [*commands(), *HOUSEKEEPING] if tuple(words[:len(c)]) == c), key=len, default="")
    text = e.message
    if command and _takes_secret(command) and re.fullmatch(r"unrecognized arguments: .*|argument \S+: ignored explicit argument .*", text):
        return UsageError(engine_words.SECRET_NOT_ON_LINE.format(command=command), e.reason, _secret_next(command, rest) or e.next_lines)
    if (m := re.fullmatch(r"unrecognized arguments: (.*)", text)) and command:
        text = f"{command} does not take {_with_values(m.group(1), rest)}. `help {command}` lists what it takes."
    elif m := re.fullmatch(r"argument (\S+): expected one argument", text):
        text = f"{m.group(1)} needs a value."
    elif m := re.fullmatch(r"argument (\S+): invalid \w+ value: '(.*)'", text):
        text = f"{m.group(1)} takes a number, not {m.group(2)}."
    return UsageError(text, e.reason, e.next_lines)


def _missing_next(command: tuple[str, ...], name: str, ns: dict) -> list[tuple[str, str]]:
    """What to run instead of the word a line leaves out (`MISSING_NEXT`): `login find <service>` for a missing `--browser`
    of `login use` and `login sign-in`, the service being the one typed."""
    line = MISSING_NEXT.get((" ".join(command), name))
    service = ns.get("service")
    if line is None or service not in SITE_NAMES:
        return []
    return [(line.format(service=service), engine_words.LOGIN_FIND_WHY.format(site=SITE_NAMES[service]))]


def parse(argv: list[str]) -> Parsed:
    """Reads one line of the new commands. Raises `UsageError`."""
    flags, rest = split_globals(argv)
    words = words_of(rest)
    if not words:  # `cli.main` answers a line of nothing or only `--json` with `help`: any other was the bare sync
        raise UsageError(SYNC_MOVED_WORDS)
    _check_words(words)
    try:
        ns = vars(build().parse_args(rest))
    except UsageError as e:
        raise _usage_words(words, e, rest) from None
    command = tuple(ns.pop("_command"))
    for key in [k for k in ns if k.startswith(("_noun", "_word"))]:
        del ns[key]
    for key, attr in (("_dry_run", "dry_run"), ("_yes", "yes"), ("_switch", "switch")):
        if ns.pop(key, False):
            setattr(flags, attr, True)
    if (value := catalog.switch_value(" ".join(command))) is not None and value in ns:  # a switch with a value: it stays an argument
        flags.switch = True
    selected = ns.get("batch_id") is not None  # `--batch` says which songs: the batch's
    for key, attr in (("_sel_all", "all"), ("_sel_rows", "rows"), ("_sel_where", "where"), ("_sel_todo", "todo"),
                      ("_sel_search", "search"), ("_sel_quality", "quality")):
        if (value := ns.pop(key, None)):
            setattr(flags, attr, value)
            selected = True
    for key in ("limit", "offset"):
        if (value := ns.pop(f"_{key}", None)) is not None:
            if value < 0:
                raise UsageError(f"--{key} cannot be negative.")
            setattr(flags, key, value)
            flags.paged = True
    if command in HOUSEKEEPING:
        if command in JOB_ARGS and "job" in JOB_ARGS[command] and "job" not in ns:
            raise UsageError(f"Say which job: {ids.FORMS['job']}.")
        if command == CALL and ns.get("method") is None:
            raise UsageError("Say which method: call <METHOD>.")
        return Parsed(command, [], ns, flags, words)
    entries = commands()[command]
    primary = catalog.primary(entries)
    if flags.switch:  # the entry the switch runs takes the words: `duplicate keep dup:3-5 --all` needs no file
        primary = next(e for e in entries if e.method == catalog.SWITCHES[" ".join(command)][1])
    if (key := catalog.match_key(command)) is not None and ns.get(key) is not None:
        # a login command's service word picks the row whose words the line must have (`login sign-in spotify` asks for no `--browser`)
        ns[key] = str(ns[key]).strip().lower()
        primary = matched_entry(command, ns[key])
        row_words = words_of_entry(primary, entries)
        if extra := next((name for name in ns if name != key and name not in row_words), None):  # a flag is never ignored
            flag = words_of_entry(catalog.primary(entries), entries)[extra].flag  # a flag, or None for a positional
            raise UsageError(NOT_TAKEN.format(command=" ".join(command), word=ns[key], flag=flag or extra.upper()))
    elif command[0] == "login" and ns.get("service") is not None:  # the rows without `match` (`login use`, `login find`) take the word as case-blind
        ns["service"] = str(ns["service"]).strip().lower()
        word = primary.params["service"].word if "service" in primary.params else None
        if word and "|" in word and ns["service"] not in word.split("|"):  # the words its positional lists are all it takes
            raise UsageError(MATCH_WORDS.format(command=" ".join(command), values=_said(word.split("|")), given=ns["service"]))
    signature = signature_of(primary.method)
    missing: UsageError | None = None
    for name, arg in words_of_entry(primary, entries).items():
        if flags.dry_run and arg.flag in GUARD_FLAGS and name in ns:
            raise UsageError(GUARD_FLAGS[arg.flag], "conflicting_flags")
        if arg.positional and arg.many:
            if name in ns and not ns[name]:
                del ns[name]
        needed = catalog.required(name, arg, signature)
        if (arg.positional and name not in ns and needed
                and not (selected and name == "track_ids")):  # --all / --rows say which songs instead
            missing = missing or UsageError(_selection_words("batch_id" in signature.parameters) if name == "track_ids"
                                            else MISSING_WORDS[(" ".join(command), name)] if (" ".join(command), name) in MISSING_WORDS
                                            else "Say on or off." if arg.type == "bool" else f"Say which {_what(name)}: {form_of(name, arg, command)}.")
        if arg.flag and name not in ns and needed and not flags.all:  # a flag the method cannot do without; the verb's own --all has its meaning without it
            missing = missing or UsageError(f"{arg.flag} is missing.", next_lines=_missing_next(command, name, ns))
    if missing is not None and ns.get("plan_id") is None:
        raise missing
    return Parsed(command, entries, ns, flags, words, missing)

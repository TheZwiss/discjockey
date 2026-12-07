"""The command line's own words (issue 39 group 1.3; design §2.3): `help`, `where`, `app open`, `app install-command` and `call`. They run
no catalogue entry and have no `HubApi` method; `catalog.HOUSEKEEPING` lists them, and T2/T3 count them.

- `help` is the way in. Without words (from a shell, also what the app binary prints for no argument) it is the short
  list: the first line says what an agent runs first, then every word with one line. `help --json` is the machine
  index: every built command with its arguments, flags, whether it writes, its job kind, the bridge methods it runs, the
  reasons it may answer with and its example (CONTRIBUTING.md > "Terminal version" has the layout). `help <noun> [<verb>]` is the same
  for one noun or one command; `help where`, `help call` and `help app open` describe these words. A command
  that is not built yet (`planned`) is in no answer.
- `where` prints the folders the way the window finds them (`library.resolve_paths`), the absolute path of this
  program and its version, `jobs_running` (the jobs of this music folder the registry says run now) and `windows_open`
  (the Discjockey windows open on this Mac, `hub/windows.py`), so an agent can check it works on the intended library
  before any write.
- `app open` opens the window (the one thing here that is not an answer): the same as the app started from the Finder.
- `app install-command [--dir PATH] [--dry-run]` makes the short name `discjockey` for the Terminal: a two-line script in
  `~/.local/bin` (or `--dir`) that runs this program. `short_name.py` decides and writes; the answer is its own.
- `call <method> [--args <json|->] [--password-stdin]` (plan v2 D4) sends the window's exact payload to a bridge method
  through the entry it names (`call.run_method`)."""
from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

from .. import REPO, __version__, short_name, tools
from .. import words as engine_words
from ..hub import catalog, ids, registry, shapes, windows
from ..hub.catalog import Entry
from ..hub.outcomes import REASONS
from ..rekordbox.locate import locate
from . import bind, call, envelope, follow, parser
from .parser import APP_INSTALL, APP_OPEN, CALL, HELP, JOB_WORDS, WHERE, Flags, Parsed

FIRST_LINE = "AI agents: run `{path} help --json` first."
GLOBAL_FLAGS = [
    {"flag": "--json", "says": "print exactly one JSON object (the envelope) on stdout; a long list comes as one page: `page` says "
                                          "which list, the offset, the limit, the total and the next offset (--limit N, --offset N)"},
    {"flag": "--jsonl", "says": "print one JSON object per line (job commands)"},
    {"flag": "--wait", "says": "seconds to wait for a job to finish before answering (job commands)"},
    {"flag": "--detach", "says": "start a job and answer at once (job commands)"},
    {"flag": "--wait-busy", "says": "seconds to wait while another Discjockey process holds the library or runs a sync (job commands)"},
    {"flag": "--verbose", "says": "show the raw facts and the details too"},
    {"flag": "--no-color", "says": "no colour in the text pages"},
]
# the command line's own words: what each does, and how it is written. `kind` is "words" (no catalogue entry).
OWN_WORDS = {
    HELP: ("Say how to use Discjockey: the short list, the machine index with --json, or one command.",
           "help --json", [{"name": "topic", "word": "WORD", "positional": True, "many": True, "required": False,
                            "type": "str", "id": None}]),
    WHERE: ("Say where Discjockey's folders and this program are, before anything is changed.", "where --json", []),
    APP_OPEN: ("Open the Discjockey window (the same as starting the app).", "app open", []),
    APP_INSTALL: ("Make the short name `discjockey` for the Terminal: a two-line script in --dir (~/.local/bin unless "
                  "you say another).", "app install-command --dry-run",
                  [{"name": "dir", "word": "--dir", "positional": False, "many": False, "required": False,
                    "type": "str", "id": None}]),
    CALL: ("Send a bridge method the window's exact payload; it changes things only as the method's own command does.", "call rekordbox_status --json",
           [{"name": "method", "word": "METHOD", "positional": True, "many": False, "required": True, "type": "str",
             "id": None},
            {"name": "args", "word": "--args", "positional": False, "many": False, "required": False, "type": "str",
             "id": None},
            {"name": "password", "word": "--password-stdin", "positional": False, "many": False, "required": False,
             "type": "bool", "id": None}]),
}
_JOB = {"name": "job", "word": ids.FORMS["job"], "positional": True, "many": False, "required": True, "type": "str",
        "id": "job"}


def _switch(name: str) -> dict:
    return {"name": name, "word": "--" + name.replace("_", "-"), "positional": False, "many": False, "required": False,
            "type": "bool", "id": None}


OWN_WORDS.update({
    parser.JOB_LIST: ("List the jobs of this music folder: running first, then the newest.", "job list", [_switch("all")]),
    parser.JOB_SHOW: ("Show one job: its state, its last events, its result when it ended (`job:<id>` or `current`).",
                      "job show current", [_JOB, _switch("log")]),
    parser.JOB_FOLLOW: ("Follow a job's events to its end, then print its answer.", "job follow current",
                        [_JOB, _switch("from_end")]),
    parser.JOB_WAIT: ("Wait for a job to end (at most --wait seconds) and print its own answer; running (exit 8) if "
                      "it goes on.", "job wait current --wait 90", [_JOB]),
    parser.JOB_STOP: ("Ask a job to stop safely after its current step; --now stops it at once (terminal jobs).",
                      "job stop current", [_JOB, _switch("now")]),
})
WRITES = ("J", "J-control", "B")
JOBS = ("J", "J-control", "RJ")


def command_path() -> str:
    """The absolute path of this program: the app's own binary, or the checkout's `bin/discjockey`."""
    if tools.is_frozen():
        return str(Path(sys.executable).resolve())
    launcher = REPO / "bin" / "discjockey"
    return str(launcher if launcher.is_file() else Path(sys.executable).resolve())


# --- help ---

def choose(entries: list[Entry]) -> Entry:
    """The entry the command runs (`call.choose`'s rule): the write when there is one, else the read."""
    return catalog.primary(entries)


# the reasons a lock of the catalogue's `locks` column answers with. The library lock is held by another job of the
# registry (`library_lock`, `data.holder` names it) or by a process the registry knows nothing of (`console`: a terminal
# run of an older Discjockey, `cli/worker._busy`; a brief save meets it as `Jobs.lock_briefly`'s `console`)
LOCK_REASONS = {"library": ("library_lock", "console"), "support": ("support_lock",),
                "rekordbox_w": ("rekordbox_lock", "rekordbox_open"), "rekordbox_r": (), "scan": ()}
LINE_REASONS = ("usage", "crashed", "conflicting_flags")  # every line can get these
JOB_REASONS = ("still_running", "stop", "stop_now", "worker_lost")  # a command that runs as a job
PLAN_REASONS = ("changed", "plan_expired", "unknown_id")  # a command that takes `--plan`
# a command that takes `--if-rev` (its method's `expect`): `ops.changed` raises it from ops.py, which the reasons scan
# does not read. Only this one: `changed` is in the entry's `answers`, and a column reason repeats none
REV_REASONS = ("rev_changed",)
_JOB_ID_REASONS = ("unknown_id", "bad_id_kind", "not_running")
# the reasons of the command line's own words (no catalogue entry): `job stop` adds the window's jobs and a lost worker
OWN_REASONS = {
    parser.JOB_SHOW: (*LINE_REASONS, *_JOB_ID_REASONS),
    parser.JOB_FOLLOW: (*LINE_REASONS, *_JOB_ID_REASONS, "still_running"),
    parser.JOB_WAIT: (*LINE_REASONS, *_JOB_ID_REASONS, "still_running"),
    parser.JOB_STOP: (*LINE_REASONS, *_JOB_ID_REASONS, "window_job", "worker_lost"),
    CALL: (*LINE_REASONS, "failed", "unknown_id", "bad_id_kind", "needs_yes", "refused"),
    APP_INSTALL: (*LINE_REASONS, "exists", "failed"),
}


def column_reasons(e: Entry) -> set[str]:
    """The reasons one entry's catalogue columns give it: the ids it resolves, the confirmation it asks for, the missing
    music folder and the records read in it, the locks it takes, what a job answers and what a plan does."""
    found: set[str] = set()
    signature = parser.signature_of(e.method)
    if any(a.resolve not in (None, *call.CLIENT_RESOLVES) for a in catalog.effective_params(e, signature).values()):
        found |= {"unknown_id", "bad_id_kind"}
    if e.needs_yes:
        found.add("needs_yes")
    if e.method not in catalog.NEEDS_NO_LIBRARY:
        # a method that works in a music folder reads its records (library.db) on the way: a file that is damaged or of
        # another version is a `StateError`, which the answer wrapper makes `config_invalid`. A command that reads
        # nothing of them says so with `never`; the settings.json readers that need no folder say it with `answers`
        found |= {"no_library", "config_invalid"}
    if e.kind in ("J", "RJ"):
        found |= set(JOB_REASONS)
    if "plan_id" in signature.parameters:
        found |= set(PLAN_REASONS)
    if "expect" in signature.parameters:
        found |= set(REV_REASONS)
    for lock in e.locks:
        found |= set(LOCK_REASONS[lock])
    return found


def reasons_of(entries: list[Entry]) -> list[str]:
    """The reasons a command may answer with: what every line can get wrong, what each entry's columns give it
    (`column_reasons`) without the ones it `never` answers, and what its method answers on its own rules (`answers`:
    a stale playlists version, a choice only the person can make, a read that has not happened yet).
    tests/test_cli_reasons.py holds the lists against the method's own refusals."""
    found = {*LINE_REASONS, "failed"}
    for e in entries:
        found |= (column_reasons(e) - e.never) | e.answers
    return sorted(found)


def _args_of(entries: list[Entry]) -> list[dict]:
    """The arguments of a command as a person types them: `word` is the form of a positional (`aiff:N`, `on|off`) or the
    flag, `id` the id kind a typed value is read as (a key of `ids.FORMS`, else None), `type` what is typed (`str` for
    anything that is resolved). `required` is `catalog.required`, except a flag of a command that offers `--all`: `--all`
    stands in for it (`parse`), as `-`, `--all` and `--rows` stand in for the songs."""
    primary = choose(entries)
    signature = parser.signature_of(primary.method)
    selecting = parser.selects(primary)
    params = parser.words_of_entry(primary, entries)  # the primary's own words and the service word of a `login` command
    all_stands_in = "--all" in parser.extra_flags(entries, {a.flag for a in params.values() if a.flag})
    switch = catalog.SWITCHES.get(" ".join(primary.command))  # the entry the command's switch runs: a word it doesn't take is not required
    switch_params = ({n for n in catalog.effective_params(e, parser.signature_of(e.method))}
                     if switch and (e := next((e for e in entries if e.method == switch[1]), None)) else None)
    out = []
    for name, arg in params.items():
        if not (arg.positional or arg.flag):
            continue  # built by `resolve` from another argument: the person never types it
        required = catalog.required(name, arg, signature) and not (all_stands_in and not arg.positional)
        if switch_params is not None and name not in switch_params:
            required = False  # the switch stands in for it (`duplicate keep --all` for the file)
        kind = arg.resolve.split(":")[0] if arg.resolve else None
        by_kind = catalog.BY_ID_KIND.get(" ".join(primary.command))  # `batch undo`: every id kind the command takes
        if by_kind and by_kind[0] == name:
            kind = by_kind[1]
        out.append({"name": name, "word": parser.form_of(name, arg, primary.command) if arg.positional else arg.flag,
                    "positional": arg.positional, "many": arg.many,
                    "required": required and not (selecting and name == "track_ids"),  # `-`, `--all`, `--rows` stand in
                    "type": "str" if arg.resolve not in (None, *call.CLIENT_RESOLVES) else arg.type,
                    "id": kind if kind in ids.FORMS else None})
    return out


def _flag_values(entries: list[Entry], args: list[dict], flags: list[str]) -> dict[str, str]:
    """The word of the value of every flag of the row that takes one (`--batch aiff:N`, `--in COLLECTION`, `--limit N`)."""
    primary = choose(entries)
    params = catalog.effective_params(primary, parser.signature_of(primary.method))
    out = {a["word"]: parser.form_of(a["name"], params[a["name"]]) for a in args
           if not a["positional"] and a["type"] != "bool"}
    command = " ".join(primary.command)
    for flag in flags:
        word = parser.VALUE_FLAGS.get(flag) or (parser.SELECTION_FLAGS.get(flag) or (None, None, None))[2]
        if (value := catalog.switch_value(command)) is not None and flag == catalog.SWITCHES[command][0]:
            word = catalog.key_of(value).upper()  # a switch with a value (`version use --link URL`)
        if word:
            out[flag] = word
    return out


def _songs(entries: list[Entry], args: list[dict], flags: list[str]) -> list[str]:
    """The ways a selecting command says which songs, each only where the command has it."""
    if not parser.selects(choose(entries)):
        return []
    forms = [f"{ids.FORMS['track']}...", "-"]
    forms += [f for f in ("--all", "--rows") if f in flags or any(a["word"] == f for a in args)]
    return forms + [a["word"] for a in args if a["word"] == "--batch"]


def usage_of(command: tuple[str, ...], args: list[dict], flags: list[str], flag_values: dict[str, str] | None = None,
             songs: list[str] | None = None, required_flags: list[str] | None = None) -> str:
    """The command as it is typed: the positionals, the flags it cannot run without, the other flags. A command that selects songs writes `(TRACK... | - | --all | --rows)` for them; a
    flag with a value prints it (`[--in COLLECTION]`); a flag the command cannot run without prints no brackets."""
    values, songs, required = flag_values or {}, songs or [], required_flags or []

    def flag(word: str, name: str = "") -> str:
        return f"{word} {values.get(word) or name.upper()}" if word in values or name else word

    words = [" ".join(command)]
    for a in args:  # the positionals first
        if not a["positional"]:
            continue
        if songs and a["name"] == "track_ids":
            words.append("(" + " | ".join(flag(f) if f == "--batch" else f for f in songs) + ")")
            continue
        word = a["word"] + ("..." if a["many"] else "")
        words.append(word if a["required"] else f"[{word}]")
    # then the flags the command cannot run without, then the others, each in their order (the signature puts a dict
    # parameter's keys last, after the guards)
    for a in sorted((a for a in args if not a["positional"] and a["word"] not in songs), key=lambda a: not a["required"]):
        if a["type"] == "bool":
            words.append(a["word"] if a["required"] else f"[{a['word']}]")
        else:
            text = flag(a["word"], catalog.key_of(a["name"]))
            words.append(text if a["required"] else f"[{text}]")
    for f in flags:
        if f in songs:
            continue
        words.append(flag(f) if f in required else f"[{flag(f)}]")
    return " ".join(words)


def cli_data_shape(entry: Entry, dry: bool) -> str | None:
    """The name of the shape of the `data` a command prints: the answer's own shape (`entry.schema`), or the one with what
    the command line adds (`shapes.CLI_DATA`). `dry`: for its `--dry-run`, the entry's `dry_run` method (`with_schemas`
    takes the row's `dry_run_method`, which is the same). None while none is mapped."""
    if dry:
        return shapes.cli_data_name(entry.dry_run, True)
    return shapes.CLI_DATA.get(entry.method) or entry.schema


def dry_run_method(entries: list[Entry]) -> str | None:
    """The method a command's `--dry-run` runs: the `dry_run` of its entry, None for a command that has none."""
    return next((e.dry_run for e in entries if e.dry_run), None)


def _form(entries: list[Entry]) -> tuple[list[dict], list[str], dict[str, str], list[str], list[str]]:
    """What `usage_of` writes for the rows `entries`: their arguments, flags, the value word of each flag, the ways to say
    which songs and the flags they cannot run without."""
    args = _args_of(entries)
    taken = {a["word"] for a in args if not a["positional"]}
    flags = parser.extra_flags(entries, taken)
    values = _flag_values(entries, args, flags)
    return args, flags, values, _songs(entries, args, flags), [a["word"] for a in args if a["required"] and not a["positional"]]


def _service_forms(command: tuple[str, ...], entries: list[Entry]) -> list[tuple] | None:
    """The forms of a command whose rows name their service (`login sign-in`: youtube and soundcloud take `--browser`,
    spotify takes none), one per set of rows that take the same words, their service words listed together
    (`youtube|soundcloud`); `_form`'s tuples. None when the command has no such rows or all of them take the same words:
    one usage says it."""
    key = catalog.match_key(command)
    if key is None or len(entries) < 2:
        return None
    groups: dict[str, list[tuple]] = {}
    for row in entries:
        form = _form([row])
        service = next((i for i, a in enumerate(form[0]) if a["name"] == key), None)
        if service is None:
            return None
        rest = json.dumps([a for i, a in enumerate(form[0]) if i != service] + [form[1], form[2]], sort_keys=True)
        groups.setdefault(rest, []).append((row, service, form))
    if len(groups) < 2:
        return None
    out = []
    for rows in groups.values():
        _, service, (args, *others) = rows[0]
        words = dict.fromkeys(w for row, _, _ in rows for w in catalog.row_words(row))
        out.append(([*args[:service], {**args[service], "word": "|".join(words)}, *args[service + 1:]], *others))
    return out


def index_entry(command: tuple[str, ...], entries: list[Entry]) -> dict:
    """One built command as `help --json` lists it. `kind` is the catalogue's (R read, RJ read that may run as a job,
    J write job, J-control stops a job, B brief save, `words` the command line's own word); `writes` is whether it
    changes anything, `job` whether it runs as a job; `dry_run` whether `--dry-run` shows what it would do. `methods`
    are the bridge methods it runs (`call` takes their names), `dry_run_method` the one `--dry-run` runs; `songs` the
    ways to say which songs; `pages` the path of the list `--json` pages (a read's own, a write: its `--dry-run`'s; null: the command's answer is never cut); `flag_values` the word of each flag's value; `required_flags` the flags it cannot run
    without (each flag argument that is `required`); `schema` the name of the shape of its data (null while none is mapped; `help <command> --json` adds it)."""
    primary = choose(entries)
    form = _form(entries)
    args, flags, values, songs, required = form
    usage = usage_of(command, *form)
    if (forms := _service_forms(command, entries)) is not None:  # `login sign-in`: one usage per set of services that take the same words
        usage = " or ".join(usage_of(command, *f) for f in forms)
        for a in args:  # a word is required only where every form requires it
            if not a["positional"] and not all(any(b["word"] == a["word"] and b["required"] for b in f[0]) for f in forms):
                a["required"] = False
        required = [a["word"] for a in args if a["required"] and not a["positional"]]
    return {"command": " ".join(command), "kind": primary.kind, "writes": primary.kind in WRITES,
            "job": primary.kind in JOBS, "pages": next((shown.pages for e in entries if (shown := catalog.dry_pages(e))), None), "args": args, "flags": flags,
            "needs_yes": any(e.needs_yes for e in entries),
            "dry_run": any(e.dry_run for e in entries), "locks": sorted({lock for e in entries for lock in e.locks}),
            "methods": list(dict.fromkeys(e.method for e in entries)),
            "dry_run_method": dry_run_method(entries), "songs": songs,
            "flag_values": values, "required_flags": required, "schema": cli_data_shape(primary, False),
            "reasons": reasons_of(entries), "example": next((e.example for e in entries if e.example), ""),
            "usage": usage}


def own_entry(command: tuple[str, ...]) -> dict:
    says, example, args = OWN_WORDS[command]
    flags = {CALL: ["--dry-run", "--yes"], APP_INSTALL: ["--dry-run"]}.get(command, [])
    values = {CALL: {"--args": "JSON|-"}, APP_INSTALL: {"--dir": "PATH"}}.get(command, {})
    return {"command": " ".join(command), "kind": "words", "writes": command in (CALL, parser.JOB_STOP, APP_INSTALL),
            "job": False, "pages": None, "args": args,
            "flags": flags, "needs_yes": False, "dry_run": command == APP_INSTALL, "locks": [], "methods": [], "dry_run_method": None,
            "songs": [], "flag_values": values, "required_flags": [], "schema": None,
            "reasons": sorted(OWN_REASONS.get(command, LINE_REASONS)), "example": example,
            "usage": usage_of(command, args, flags, values), "says": says}


def index() -> list[dict]:
    """Every built command, the command line's own words first."""
    own = [own_entry(c) for c in parser.HOUSEKEEPING]
    return own + [index_entry(c, e) for c, e in sorted(parser.commands().items())]


def call_methods() -> list[str]:
    """The bridge methods `call` accepts: every method of a built or cli-first entry, except the window's own, the
    dropped and the ones that only stop a job."""
    return sorted({e.method for e in catalog.ENTRIES if not e.planned and e.kind not in ("W", "dropped", "J-control")})


def _short(found: dict) -> dict:
    """What the text page of one command shows: its usage and whether it changes anything (and what it does, where the
    row has a sentence)."""
    short = {"command": found["command"], "usage": found["usage"], "writes": found["writes"], "example": found["example"]}
    return {**short, "says": found["says"]} if found.get("says") else short


def _list_page() -> list[dict]:
    """The short list: one line per noun (the verbs it has), then the command line's own words."""
    nouns: dict[str, list[str]] = {}
    for cmd in sorted(parser.commands()):
        nouns.setdefault(cmd[0], []).append(" ".join(cmd[1:]))
    rows = [{"word": noun, "does": f"{engine_words.NOUN_WORDS[noun]} ({', '.join(v for v in verbs if v)})"
             if any(verbs) else engine_words.NOUN_WORDS[noun]} for noun, verbs in nouns.items()]
    rows += [{"word": " ".join(cmd), "does": OWN_WORDS[cmd][0]} for cmd in parser.HOUSEKEEPING]
    return rows


def with_schemas(rows: list[dict]) -> list[dict]:
    """The rows of `help <command> --json` with the schemas: `data_schema` (the JSON Schema of the shape that answers the
    command, null when none is mapped) and `dry_run_schema` (the same for the method `--dry-run` runs)."""
    def schema_of(name: str | None) -> dict | None:
        return shapes.json_schema(name) if name else None
    return [{**row, "data_schema": schema_of(row["schema"]),
             "dry_run_schema": schema_of(shapes.cli_data_name(row["dry_run_method"], True))} for row in rows]


def run_help(parsed: Parsed) -> dict:
    topic = parsed.args.get("topic") or []
    flags: Flags = parsed.flags
    path = shlex.quote(command_path())  # a line a shell can take, also where the path holds a space
    if not topic:
        if flags.json:
            return envelope.envelope("help", "ok", message=FIRST_LINE.format(path=path), data={
                "command": command_path(), "version": __version__, "global_flags": GLOBAL_FLAGS, "commands": index(), "call_methods": call_methods()})
        return envelope.envelope(
            "help", "ok", message=FIRST_LINE.format(path=path), data={"commands": _list_page()},
            next=[{"run": f"{path} help <word> [<verb>]", "why": "one word or command in detail"}])
    every = index()
    found = []
    for length in range(len(topic), 0, -1):  # `upgrade apply x --help` shows `upgrade apply`: words from the end drop off
        found = [c for c in every if c["command"].split()[:length] == topic[:length]]
        if found:
            break
    if not found:
        words = sorted({c["command"].split()[0] for c in index()})
        return envelope.usage("help", f"There is no command called {' '.join(topic)}. The words so far: "
                                      f"{', '.join(words)}.")
    return envelope.envelope("help", "ok", data={"commands": with_schemas(found) if flags.json else [_short(c) for c in found]})


# --- where ---

def run_where(parsed: Parsed) -> dict:
    here = bind.resolved()
    paths = here.paths
    place = locate()
    music = {"path": str(paths.root) if paths is not None else str(here.music_folder) if here.music_folder else None,
             "state": here.problem or "ok"}
    buy_list = paths.not_lossless_md if paths is not None else None
    return envelope.envelope("where", "ok", message="Where Discjockey keeps its things.", data={
        "music": music, "not_lossless": str(buy_list) if buy_list is not None and buy_list.is_file() else None,
        "support": str(here.support), "rekordbox": str(place.db) if place is not None else None,
        "command": command_path(), "version": __version__, "sandbox": None,
        "jobs_running": registry.Registry(here.support).running(music["path"]),
        "windows_open": windows.count_open(here.support)})


# --- app open ---

def open_app() -> int:
    """Opens the window (no caffeinate: the window keeps the Mac awake itself while it changes the library). It opens
    without a music folder too: Setup, or the missing-folder screen, takes over. Imports the hub (and so yt-dlp) here,
    after `tools.activate()`."""
    from ..hub import app
    return app.main(bind.resolved())


# --- app install-command ---

def run_install(parsed: Parsed) -> dict:
    """`app install-command`: the folder (`--dir`, `~` expanded and relative to where the line is typed, else
    `~/.local/bin`), this program as the target, the PATH as it is; `short_name.install` makes or tells (`--dry-run`)."""
    given = parsed.args.get("dir")
    folder = Path(given or short_name.DEFAULT_FOLDER).expanduser()
    if not folder.is_absolute():
        folder = Path.cwd() / folder
    done = short_name.install(folder, command_path(), dry_run=parsed.flags.dry_run, path_env=os.environ.get("PATH", ""))
    return envelope.envelope("app install-command", done.outcome, reason=done.reason, message=done.message,
                             data=done.data, person_steps=done.person_steps)


# --- call ---

def run_call(parsed: Parsed) -> dict:
    method, text = parsed.args["method"], parsed.args.get("args_text")
    password_stdin = parsed.args.get("password_stdin", False)
    if text == "-" and password_stdin:
        return envelope.usage("call", "--args - and --password-stdin both read stdin: send the arguments in --args.")
    args: object = {}
    if text is not None:
        try:
            args = json.loads(sys.stdin.read() if text == "-" else text)
        except ValueError as e:
            return envelope.usage("call", f"--args is not JSON: {e}.")
    password = (lambda: call.read_secret(call.SECRET_PROMPTS.get(method, engine_words.SECRET_PROMPT))) if password_stdin else None
    return call.run_method(method, args, parsed.flags, password=password)


def run(parsed: Parsed) -> dict:
    """The answer of `help`, `where`, `app install-command` or `call` (`app open` is `open_app`)."""
    if parsed.command in JOB_WORDS:  # `job wait` and `job follow` take --wait and --jsonl; the others answer at once
        allowed = ("--wait", "--jsonl") if parsed.command in (parser.JOB_WAIT, parser.JOB_FOLLOW) else ()
        return call.refuse_job_flags(parsed.flags, " ".join(parsed.command), allowed) or follow.run(parsed)
    if parsed.command != CALL:  # `call` runs its method's entry, which looks at the flags itself
        if (refused := call.refuse_job_flags(parsed.flags, " ".join(parsed.command))) is not None:
            return refused
    return {HELP: run_help, WHERE: run_where, APP_INSTALL: run_install, CALL: run_call}[parsed.command](parsed)

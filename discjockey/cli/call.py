"""The one runner (issue 39, plan v2 §3.1): `run(entry, args, flags)` runs a catalogue entry and answers its envelope.
Kinds R (read) and B (brief save) call the `HubApi` method directly; J (a write job) and RJ (a read that can take
minutes: no locks) create a registry job and start its worker process (`start_job`), and the client that follows it
(`follow.attach`: `--detach`, `--wait`, the default wait) answers. Nothing here computes a fact: it resolves what the person typed
through `HubApi.resolve`, calls the method the entry names and wraps the answer. `run_method` is `call <method>`: it
picks the entry the method's arguments name and runs it through `run`, so `call` is never a way around an entry's
refusals (`needs_yes`, `--dry-run`, the locks)."""
from __future__ import annotations

import getpass
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from datetime import datetime

from .. import tools, words
from ..hub import catalog, ids, registry, select
from ..hub.catalog import Entry
from ..rekordbox import lock as rb_lock
from ..rekordbox.locate import locate
from . import bind, envelope, follow, worker
from .parser import (BATCH_SELECTION_WORDS, GUARD_FLAGS, NOT_BUILT, PAGING_ON_RUN,
                     PLAN_ON_DRY_RUN, SELECTION_WORDS, SWITCH_WORDS, SYNC_DRY_RUN_WORDS, Flags, UsageError,
                     matched_entry, parameters_of, parse, selects, signature_of)

FIXED_NEEDS_WORDS = "{method} needs {keys} with one of the values it takes."
FIXED_GIVEN_WORDS = "{method} takes {key} {takes} here, not {given}."
FIXED_HINTS = {("preview_playlist_change", "read_unread"):  # a fixed value that leaves something out says what to do instead
               "This call can't read playlists that are not read yet; `playlist check LINK` reads one."}
JOB_FLAGS_WORDS = "{command} answers at once: {given} is for a command that runs as a job."
START_WAIT_S = 15.0  # how long the client waits for a worker to leave `queued` (with --wait-busy: that much more)
FOLLOW_POLL_S = 0.05
_children: list[subprocess.Popen] = []  # workers this process started and has not seen end (reaped at the next start)
WINDOW_WORDS = {"native_dialog": "it opens a macOS dialog, which only the window can show",
                "closes_window": "it closes the window, which only the window has",
                "binds_folder": "it connects the music folder and starts watching it, which only the window does (`setup status` says how the folder stands)"}


def command_of(entry: Entry) -> str:
    return " ".join(entry.command) or entry.method


# The `resolve` kinds the command line answers itself (never sent to `HubApi.resolve`, tests/test_hub_catalog.py): `stdin`
# is a secret read from standard input (`login qobuz --password-stdin`).
CLIENT_RESOLVES = frozenset({"stdin"})
SECRET_PROMPTS = {"setup_qobuz_login": words.QOBUZ_PASSWORD_PROMPT}  # method -> the prompt a person at a terminal sees (`words.SECRET_PROMPT` else)


class SecretStopped(Exception):
    """Ctrl-C at the hidden prompt of a secret: the command is stopped, nothing was started."""


def read_secret(prompt: str = words.SECRET_PROMPT) -> str:
    """A secret (a password) from the person or the caller, never from the line or the environment: at a terminal a hidden
    prompt on stderr (nothing is echoed, nothing lands in the shell's history), else all of standard input without its
    last line break (an agent pipes it). Ctrl-C at the prompt raises `SecretStopped`; end of input at it is an empty secret,
    which the command's own check refuses."""
    if sys.stdin is None:  # standard input closed (`<&-`): nothing was sent
        return ""
    try:
        at_terminal = sys.stdin.isatty()
        if not at_terminal:
            return sys.stdin.read().rstrip("\r\n")
    except (OSError, ValueError):  # no usable standard input (closed, or a caller that gave none): nothing was sent
        return ""
    try:
        return getpass.getpass(prompt, stream=sys.stderr)
    except EOFError:
        return ""
    except KeyboardInterrupt:
        raise SecretStopped from None


class StdinProblem(Exception):
    """What came on stdin is not a list of ids."""


def _stdin_lines() -> list[str]:
    """The ids `-` stands for: one per line, or one JSON array of texts (`… list --json | jq '[.data.rows[].track_id]'`)."""
    text = sys.stdin.read().strip()
    if text.startswith("["):
        try:
            values = json.loads(text)
        except ValueError:
            raise StdinProblem("Standard input starts like a JSON list but is not one.") from None
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            raise StdinProblem("A JSON list on standard input holds ids, as texts.")
        found = [v.strip() for v in values]
    else:
        found = [line.strip() for line in text.splitlines() if line.strip()]
    if not found:
        raise StdinProblem("Nothing came on standard input: `-` reads the ids from it.")
    return found


def _resolved(api, command: str, arg: catalog.Arg, value: object, song: str | None = None) -> tuple[object, dict | None]:
    """What `HubApi.resolve` makes of the typed `value`, or the envelope of why not. `song` is the song's id as typed,
    for a version (`candidate`): its refusals say how to search that song."""
    values = list(value) if isinstance(value, (list, tuple)) else [value]
    if values == ["-"] and arg.many:
        try:
            values = _stdin_lines()  # "-" reads the ids from stdin
        except StdinProblem as e:
            return None, envelope.usage(command, str(e))
    answer = api.resolve(arg.resolve, [str(v) for v in values], **({"song": song} if song else {}))
    if not answer.get("ok"):
        return None, envelope.from_answer(command, answer)
    resolved = answer["resolved"]
    return (resolved if arg.many else resolved[0]), None


def _arguments(entry: Entry, args: Mapping, command: str, api, exact: bool,
               chosen: tuple[str, ...] = ()) -> tuple[dict, dict | None]:
    """The method's arguments from what the person typed (resolved through `HubApi.resolve`, the entry's `fixed` values
    added), or the envelope of why not. A resolved value that is a mapping spreads: each other argument of the entry
    that is derived (no word of its own) with the same `resolve` kind takes the key of its name, the argument itself
    the key of its own name. `chosen` names the arguments the engine already answered (the songs a selection
    picked): they are ids and are not resolved again."""
    kwargs = dict(args)
    if not exact:
        params = catalog.effective_params(entry, signature_of(entry.method))
        for name, arg in params.items():
            if arg.resolve in CLIENT_RESOLVES and kwargs.get(name) is True:  # the flag said "read it": from the person or stdin
                if entry.kind in ("J", "RJ", "B") and (refused := _prejob(entry, command, {**kwargs, name: None}, api)[0]) is not None:
                    return {}, refused  # the refusals that need no secret come first: nobody types a password for a refused line
                try:
                    kwargs[name] = read_secret(SECRET_PROMPTS.get(entry.method, words.SECRET_PROMPT))
                except SecretStopped:
                    return {}, envelope.problem(command, "stopped", "stop")
        spread_done: set[str] = set()  # made from another argument's value: not resolved again
        typed_song = next((str(kwargs[n]) for n, a in params.items() if a.resolve == "track" and isinstance(kwargs.get(n), str)), None)
        for name, arg in params.items():
            if arg.resolve and arg.resolve not in CLIENT_RESOLVES and name in kwargs and name not in chosen and name not in spread_done:
                value, failed = _resolved(api, command, arg, kwargs[name], typed_song if arg.resolve == "candidate" else None)
                if failed is not None:
                    return {}, failed
                spread = [other for other, o in params.items() if other != name and o.resolve == arg.resolve
                          and o.flag is None and not o.positional]
                if isinstance(value, Mapping) and spread:  # one typed word several arguments are made of (`--in`: `view`, `key`)
                    kwargs.update({other: value[other] for other in spread})
                    spread_done.update(spread)
                    value = value[name]
                kwargs[name] = value
    kwargs.update(entry.fixed)
    return _packed(kwargs), None


def _packed(kwargs: Mapping) -> dict:
    """`kwargs` with every dotted key (`op.playlist`, a key of a TypedDict parameter: the entry's words and its `fixed`
    values) moved into its dict (`op`). A dict the caller gave whole (`call --args`) is copied, never changed in place;
    a parameter none of whose keys was given stays out. This is transport: nothing is computed or checked here."""
    out = {name: value for name, value in kwargs.items() if "." not in name}
    for name, value in kwargs.items():
        if "." in name:
            head, key = name.split(".", 1)
            out[head] = {**out.get(head, {}), key: value}  # `_pick` leaves no entry for a non-dict `head` that has fixed keys
    return out


NOTHING_LEFT = {"total": 0, "done": 0, "skipped": 0, "failed": 0, "results": []}  # the data of a run of no songs


def _listing(entry: Entry, command: str, flags: Flags) -> tuple[dict | None, dict | None]:
    """The listing `--all` or `--rows` names (`select.parse`'s words), or the envelope of why the flags are wrong."""
    if flags.all:
        verb = catalog.ALL_OF.get(command)
        if verb is None:
            return None, envelope.usage(command, f"{command} has no --all. Name the songs, or use --rows.")
        takes = catalog.ALL_NARROWS.get(command, ())
        if (clash := [w for w, field, v in (("--in", "where", flags.where), ("--todo", "todo", flags.todo),
                                            ("--search", "search", flags.search), ("--quality", "quality", flags.quality))
                      if v and field not in takes]):
            return None, envelope.usage(command, f"{clash[0]} narrows --rows; --all is the verb's own list.",
                                        "conflicting_flags")
        return {"verb_all": verb, **({"in": flags.where} if flags.where else {})}, None
    if flags.todo and flags.where:
        return None, envelope.usage(command, "--in and --todo name two different lists: choose one.", "conflicting_flags")
    listing = {"in": flags.where, "search": flags.search, "quality": flags.quality, "group": flags.todo}
    return {k: v for k, v in listing.items() if v is not None}, None


BAD_IN_WITH_CDJ = ("--all --todo cdj is the whole group of files CDJs won't play well; --in can't narrow it.")
BAD_ALL_TODO = "--all takes --todo cdj, the group of files CDJs won't play well; no other group has a Convert all."


def _all_scope(args: Mapping, flags: Flags, command: str, api) -> tuple[dict, dict | None]:
    """`aiff convert --all [--in C | --todo cdj]` (design §7.3): the scope `make_aiff` takes, `lossless` in a collection
    (`--in`, resolved by `HubApi.resolve`; none is all of them) or the CDJ group. Also the dry run of `aiff rename --all
    [--in C]`: its plan is the collection's, so it says what waits too (the run selects the same songs through
    `select_listing`). Returns the arguments with `scope`, or the envelope of why not."""
    if clash := [w for w, v in (("--search", flags.search), ("--quality", flags.quality),
                                ("--todo", flags.todo if command != "aiff convert" else None)) if v]:
        return {}, envelope.usage(command, f"{clash[0]} narrows --rows; --all is the verb's own list.", "conflicting_flags")
    if flags.todo is not None:
        if flags.where:
            return {}, envelope.usage(command, BAD_IN_WITH_CDJ, "conflicting_flags")
        if flags.todo != "cdj":
            return {}, envelope.usage(command, BAD_ALL_TODO)
        return {**args, "scope": {"kind": "cdj"}}, None
    answer = api.resolve("collection", [flags.where or "all"])
    if not answer.get("ok"):
        return {}, envelope.from_answer(command, answer)
    return {**args, "scope": {"kind": "lossless", **answer["resolved"][0]}}, None


def _selection(entry: Entry, args: Mapping, flags: Flags, command: str, api) -> tuple[dict, dict | None]:
    """The songs of a bulk write (design §7.3): exactly one of the ids typed (or `-`), `--all` and `--rows`, with
    `--rows` narrowed by `--in` / `--todo` and `--search` / `--quality`. `--all` and `--rows` are answered by
    `HubApi.select_listing`, the engine's one rule for which rows a listing shows; the ids go to the method as they
    are. Returns the arguments with `track_ids` filled, or the envelope of why not."""
    typed = bool(args.get("track_ids"))
    batchable = "batch_id" in parameters_of(entry.method)  # `check done --batch aiff:n`: a batch names its own songs
    batch = args.get("batch_id") is not None
    words = BATCH_SELECTION_WORDS if batchable else SELECTION_WORDS
    forms = [name for name, on in (("the song ids", typed), ("--all", flags.all), ("--rows", flags.rows),
                                   ("--batch", batch)) if on]
    narrowing = any((flags.where, flags.todo, flags.search, flags.quality))
    if len(forms) > 1:
        return {}, envelope.usage(command, f"{' and '.join(forms)} say different things: choose one. {words}",
                                  "conflicting_flags")
    if not forms:
        return {}, envelope.usage(command, words)
    if narrowing and not flags.rows and not (flags.all and command in catalog.ALL_NARROWS):
        return {}, envelope.usage(command, "--in, --todo, --search and --quality narrow --rows; they mean nothing "
                                           "without it.", "conflicting_flags")
    if batch:
        return {**args, "track_ids": []}, None
    if typed:
        return dict(args), None
    if flags.all and ((command in catalog.ALL_METHOD and command not in catalog.ALL_OF)  # a scope, not a list of songs
                      or (command == "aiff rename" and flags.dry_run)):
        return _all_scope(args, flags, command, api)
    listing, failed = _listing(entry, command, flags)
    if failed is not None:
        return {}, failed
    if flags.all and command == "aiff rename" and args.get("plan_id"):
        listing = {**listing, "plan": args["plan_id"]}  # the run answers for the plan's songs too (V1.10's plan rule)
    answer = api.select_listing(listing)
    if not answer.get("ok"):
        return {}, envelope.from_answer(command, answer)
    if not answer["ids"] and command in catalog.AIFF:  # no song to convert or rename: done, the dry run says so too
        return {}, envelope.envelope(command, "ok", message=answer.get("message") or select.NO_ROWS, data=NOTHING_LEFT)
    if not answer["ids"] and command in catalog.MISSING:  # no song waits for the action: done, the dry run says so too
        message = answer.get("message") or select.NO_ROWS
        nothing = {"action": entry.fixed["action"], "items": [], "n": 0, "ids": [], "skipped": 0, "words": message,
                   "button": None, "none_text": None, "why_text": None, "confirm": None}  # a dry run keeps its own shape
        return {}, envelope.envelope(command, "ok", message=message, data=nothing if flags.dry_run else NOTHING_LEFT)
    if not answer["ids"] and answer.get("message") and not flags.dry_run:  # a verb's "all" with nothing left is done (R29)
        return {}, envelope.envelope(command, "ok", message=answer["message"], data=NOTHING_LEFT)
    return {**args, "track_ids": answer["ids"]}, None


def _plan_entry(command: str, kwargs: Mapping) -> tuple[Entry, dict]:
    """The `--dry-run` of an AIFF command: the command's `aiff_plan` entry and its arguments, the scope the write would
    run (`make_aiff`'s own, or the songs of `convert` / `rename`) and the entry's `only` (Rename's answer alone)."""
    entry = catalog.entry_of("aiff_plan", command)
    scope = kwargs.get("scope") or {"kind": "tracks", "tracks": kwargs.get("track_ids") or []}
    return entry, {"scope": scope, **entry.fixed}


def _dry_run(entry: Entry, command: str, kwargs: Mapping, api, flags: Flags | None = None) -> dict:
    """The entry's `--dry-run` (design §7.1): its `dry_run` method on the last scan, answering `as_of.scanned_at` and,
    when a watched folder changed after that scan, `next: library scan`. An answer that lists its items (each with a
    `key`) is stored as a plan (`plan_store`: the plan file a dry run writes) and its id is `data.plan_id`, which
    `--plan` runs (a switch's entry saves it under the line with its flag: `sync run --auto-upgrade-only`, which an
    expired plan says to repeat; the whole sync's plan is `sync_preview`'s own). A dry run that reads nothing a scan holds
    (`catalog.NO_SCAN_HINT`: a limit's what-if, a folder check) says no scan hint. With `--json` (`flags`) the list the dry run's entry pages (`catalog.dry_pages`) is
    cut to the page after the plan was saved from the whole answer, so the plan holds every item."""
    method = entry.dry_run or entry.method
    answer = getattr(api, method)(**{k: v for k, v in kwargs.items() if k in parameters_of(method)})
    env = envelope.from_answer(command, answer, as_of=envelope.as_of(api))
    if env["outcome"] == "ok":
        line = f"{command} {flag}" if (flag := catalog.switch_of(entry)) else command
        if (plan_id := api.save_plan(command, answer, line)) is not None:
            env["data"]["plan_id"] = plan_id
            env["data"].pop("plan_extra", None)  # the plan holds it (`save_plan` read the answer); the page and JSON do not repeat it
        env = _with_words(env, method, answer, api)  # a dry run that has something to say beside its facts
        if method not in catalog.NO_SCAN_HINT:
            env["next"] += [n for n in api.scan_next(planned="plan_id" in env["data"]) if n not in env["next"]]
    env = envelope.noted(env, method, dry=True)
    if flags is not None and flags.json and (shown := catalog.dry_pages(entry)) is not None:
        env = paged(shown, env, flags)
    return env


def _with_words(env: dict, method: str, answer: Mapping, api) -> dict:
    """`env` (an ok answer of `method`) with what the command line says beside the answer's facts (`api.result_words`):
    its `message`, its `person_steps` (`setup music`: reopen the window that shows another library) and the names it gives
    `data` (`batch undo moves:N --dry-run`: `moves:<n>`)."""
    words = api.result_words(method, answer)
    if words.get("ok") and words.get("message"):
        env["message"] = words["message"]
    if words.get("ok") and words.get("data"):
        env["data"] = {**env["data"], **words["data"]}
    if words.get("ok") and words.get("person_steps"):
        env["person_steps"] = [*env["person_steps"], *words["person_steps"]]
    return env


def _needs_yes(entry: Entry, command: str, kwargs: Mapping | None = None, api=None, flags: Flags | None = None) -> dict:
    """`refused`, `needs_yes`: the window asks first and this command never asks. `message` is the window's question (the
    dry run's `confirm`, its title and body; else `Entry.confirm`, the command's own sentence), `data` what the dry run
    shows (as `--dry-run` answers it, its plan id too, a page of it with `--json`) for a command that has one, so the
    person sees what `--yes` would do. Without `api` (a command with no dry run) nothing is looked at."""
    dry = _dry_run(entry, command, kwargs, api, flags) if entry.dry_run and api is not None else None
    shown = dry is not None and dry["outcome"] == "ok"
    asked = dry["data"].get("confirm") if shown else None
    message = f"{asked['title']} {asked['body']}" if asked else catalog.confirm_words(entry)
    return envelope.problem(command, "refused", "needs_yes", message,
                            data=dry["data"] if shown else None, as_of=dry["as_of"] if shown else None,
                            page=dry["page"] if shown else None)


YES_DROPPED = ("--json", "--jsonl", "--no-color", "--verbose")  # how the answer is printed, not what the line does
YES_PAGING = ("--limit", "--offset")  # page a dry run's list; a write refuses them (`PAGING_ON_RUN`)
YES_STDIN = ("-", "--password-stdin")  # a line that reads stdin is not runnable as it stands
YES_SWITCHES = ("--all", "--rows")  # the lines that choose the songs themselves (design §7.3) ...
YES_NARROWING = ("--in", "--todo", "--search", "--quality")  # ... and the words that narrow them


def yes_next(argv: list[str], env: dict) -> dict:
    """A `needs_yes` refusal that names no next step gets the line that does it: the typed line without the paging and
    output flags, with `--yes` (design §4.3: every refusal carries `next`), naming the songs the question was about
    (`_naming_the_asked`). No line for one that reads stdin (a `-` word, `--args -`, `--args=-`, `--password-stdin`): the
    person has to supply that again. No `--plan`: no `needs_yes` entry's dry run stores a plan (a catalog test keeps it
    so), so the line needs none."""
    if env.get("outcome") != "refused" or env.get("reason") != "needs_yes" or env.get("next"):
        return env
    line, skip = [], False
    for word in argv:
        if skip:
            skip = False
        elif word in YES_PAGING:
            skip = True
        elif word not in YES_DROPPED and not word.startswith(tuple(f"{flag}=" for flag in YES_PAGING)):
            line.append(word)
    if any(word in YES_STDIN or word.endswith("=-") for word in line):
        return env
    line = _naming_the_asked(line, env.get("data"))
    return {**env, "next": [{"run": shlex.join([*line, "--yes"]), "why": words.YES_WHY}]}


def _naming_the_asked(line: list[str], data: object) -> list[str]:
    """`line` with the songs the question was about (the dry run's `ids`) in place of how they were chosen, when the line
    could reach others by the time it runs: `--all` and `--rows` choose again, and a song the question skipped may run by
    then. A dry run that names no `ids`, or a line whose typed songs all run, is returned as it is."""
    asked = data.get("ids") if isinstance(data, Mapping) else None
    if not asked:
        return line
    parsed = parse(line)
    if not parsed.entries or not (parsed.flags.all or parsed.flags.rows or data.get("skipped")):  # `call` names them in --args
        return line
    drop = {*YES_SWITCHES, *(parsed.args.get("track_ids") or ())}
    kept, skip = [], False
    for word in line:
        if skip:
            skip = False
        elif word in YES_NARROWING:
            skip = True
        elif word not in drop and not word.startswith(tuple(f"{flag}=" for flag in YES_NARROWING)):
            kept.append(word)
    at = kept.index(parsed.command[-1]) + 1  # straight after the command, so no flag takes a song as its value
    return [*kept[:at], *asked, *kept[at:]]


def job_flags(flags: Flags, allowed: tuple[str, ...] = ()) -> list[str]:
    """The job flags (`--detach`, `--wait`, `--wait-busy`, `--jsonl`) the line carries, except the ones in `allowed`."""
    given = [word for word, on in (("--detach", flags.detach), ("--wait", flags.wait is not None),
                                   ("--wait-busy", flags.wait_busy is not None), ("--jsonl", flags.jsonl)) if on]
    return [word for word in given if word not in allowed]


def refuse_job_flags(flags: Flags, command: str, allowed: tuple[str, ...] = ()) -> dict | None:
    """The usage error (`bad_args`, exit 2) of a command that answers at once and was given a job flag: a flag a command
    does not take is never ignored (design §2.2). None when the line carries none."""
    given = job_flags(flags, allowed)
    if not given:
        return None
    return envelope.usage(command, JOB_FLAGS_WORDS.format(command=command, given=" and ".join(given)))


def run(entry: Entry, args: Mapping, flags: Flags, *, api=None, exact: bool = False,
        missing: UsageError | None = None) -> dict:
    """Runs one entry. `args` are the method's parameters by name as the person gave them (what the command line
    typed; `resolve` turns them into arguments), or, with `exact` (`call`), already the bridge's own arguments.
    `missing`: what the line leaves out (`Parsed.missing`, only held back for a line with `--plan`): said once the plan
    is known to be this command's."""
    command = command_of(entry)
    args = catalog.method_args(entry, args)  # the words that picked the entry are not the method's
    if entry.kind in ("W", "dropped"):
        return envelope.usage(command, f"{entry.method} is not a command of the command line.")
    if entry.planned:
        return envelope.usage(command, NOT_BUILT.format(command=command))
    if entry.kind == "J-control":
        return envelope.usage(command, f"{entry.method} is the window's Stop safely: use `job stop <job>`.")
    if flags.dry_run and not entry.dry_run:
        return envelope.usage(command, f"{command} has no --dry-run: it does not change anything or it cannot be tried first.")
    if flags.dry_run and args.get("plan_id") is not None:  # `--plan` runs a plan and a dry run makes one: before any song is looked up
        return envelope.usage(command, PLAN_ON_DRY_RUN, "conflicting_flags")
    if flags.paged and not flags.dry_run and entry.kind in ("J", "B") and not (entry.needs_yes and not flags.yes):
        return envelope.usage(command, PAGING_ON_RUN)  # a count word on a write reads as "do this many": the paging is the dry run's list (or the refusal that shows it)
    if not flags.dry_run and entry.kind not in ("R", "B", "J", "RJ"):
        return envelope.usage(command, NOT_BUILT.format(command=command))
    if entry.needs_yes and not flags.yes and not flags.dry_run and not entry.dry_run and not _checks_first(entry):
        # nothing to show: refused before anything is looked up (a command with a prejob check resolves its arguments first)
        return _needs_yes(entry, command)
    api = api or bind.default()
    if (refused := _plan_checked(entry, command, args, api)) is not None:  # first: whatever the selection is
        return refused
    if missing is not None:
        return envelope.usage(command, missing.message, missing.reason)
    chosen: tuple[str, ...] = ()
    if not exact and selects(entry):
        args, failed = _selection(entry, args, flags, command, api)
        if failed is not None:
            return failed
        chosen = (("track_ids",) if flags.all or flags.rows or args.get("batch_id") is not None else ()
                  ) + (("scope",) if "scope" in args else ())
    elif any((flags.all, flags.rows, flags.where, flags.todo, flags.search, flags.quality)):
        return envelope.usage(command, f"{command} takes no selection words (--all, --rows, --in, --todo, --search, "
                                       "--quality).")
    kwargs, failed = _arguments(entry, args, command, api, exact, chosen)
    if failed is not None:
        return failed
    if flags.all and not exact and command in catalog.ALL_METHOD:  # the verb's own `--all` (the window's button)
        if kwargs.get("mode") not in (None, "same_track"):
            return envelope.usage(command, select.ALL_IS_SAME_TRACK, "conflicting_flags")
        if not flags.dry_run:
            entry = catalog.entry_of(catalog.ALL_METHOD[command], command)
            kwargs = {k: v for k, v in kwargs.items() if k in parameters_of(entry.method)}
    if flags.dry_run:
        # a version guard on a dry run would be dropped (the preview has no such parameter): say so, as the parser does
        for name, arg in catalog.effective_params(entry, signature_of(entry.method)).items():
            if arg.flag in GUARD_FLAGS and kwargs.get(name) is not None:
                return envelope.usage(command, GUARD_FLAGS[arg.flag], "conflicting_flags")
        if entry.dry_run == "aiff_plan" and entry.method != "aiff_plan":  # Convert, Rename, Make all: the one `AiffPlan`
            entry, kwargs = _plan_entry(command, kwargs)
        if entry.dry_run == entry.method and entry.kind in ("J", "RJ"):  # the read is the job (`aiff_plan`): a worker runs it
            return start_job(entry, kwargs, command, flags)
        return refuse_job_flags(flags, command) or _dry_run(entry, command, kwargs, api, None if exact else flags)  # answers at once
    asks = True
    if entry.kind in ("J", "RJ", "B"):
        refused, asks = _prejob(entry, command, kwargs, api)
        if refused is not None:
            return refused  # before the confirmation: a write the engine refuses is never offered for `--yes`
    if entry.needs_yes and asks and not flags.yes:
        return _needs_yes(entry, command, kwargs, api, None if exact else flags)
    if entry.kind in ("J", "RJ"):
        return start_job(entry, kwargs, command, flags)
    if (refused := refuse_job_flags(flags, command)) is not None:  # an R or B method answers at once
        return refused
    answer = getattr(api, entry.method)(**kwargs)
    env = envelope.from_answer(command, answer, as_of=envelope.as_of(api) if entry.kind in ("R", "RJ") else None)
    if entry.kind == "B" and env["outcome"] == "ok":  # a brief save says what it did as a finished job does
        env = _with_words(env, entry.method, answer, api)
    env = envelope.noted(env, entry.method)
    return paged(entry, env, flags) if flags.json and not exact else env


def paged(entry: Entry, env: dict, flags: Flags) -> dict:
    """`env` with the list `entry.pages` names (a dotted path for a nested list) cut to `--offset` / `--limit` (0 = all)
    and the envelope's `page` saying which slice it is (design §4.2): `total` is the whole list's length, `next_offset`
    the offset of the next page or None on the last. The other lists of the answer that hold the same files
    (`catalog.PAGED_WITH`) keep the entries of the page's rows, matched by `key`, and on the first page the entries no
    row of the whole list has (a change's renames). An entry without `pages`, a problem, or a list that is missing or
    null is returned as it is (`page` stays null). Never changes `env`'s data."""
    if not entry.pages or env["outcome"] != "ok" or not isinstance(env["data"], dict):
        return env
    whole = _list_at(env["data"], entry.pages)
    if whole is None:
        return env
    end = len(whole) if flags.limit == 0 else flags.offset + flags.limit
    rows = whole[flags.offset:end]
    data = _with_list(env["data"], entry.pages, rows)
    for path in catalog.PAGED_WITH.get(entry.method, ()):
        if (also := _list_at(data, path)) is not None:
            on_page, of_list = {r["key"] for r in rows}, {r["key"] for r in whole}
            data = _with_list(data, path, [x for x in also if x["key"] in on_page
                                           or (flags.offset == 0 and x["key"] not in of_list)])
    page = {"list": entry.pages, "offset": flags.offset, "limit": flags.limit, "total": len(whole),
            "next_offset": flags.offset + len(rows) if flags.offset + len(rows) < len(whole) else None}
    return {**env, "data": data, "page": page}


def _list_at(data: Mapping, path: str) -> list | None:
    """The list at the dotted `path` of `data`, None when a part is missing or null."""
    for part in path.split("."):
        data = data.get(part) if isinstance(data, Mapping) else None
    return data if isinstance(data, list) else None


def _with_list(data: Mapping, path: str, rows: list) -> dict:
    """A copy of `data` with the list at the dotted `path` replaced by `rows` (every dict along the path copied)."""
    head, _, rest = path.partition(".")
    return {**data, head: _with_list(data[head], rest, rows) if rest else rows}


def _plan_checked(entry: Entry, command: str, args: Mapping, api) -> dict | None:
    """The refusal of a `--plan` that is no plan of this command (design §7.1), None when the line has no `--plan` or
    the plan is this command's. It comes before the selection is judged and before any job, so an empty selection
    (`upgrade apply --all`, `aiff rename` with no song) never hides a plan of another command and a refused plan leaves
    no job. The command a dry run saves its plan under is the command line, a switch's flag included
    (`_dry_run`'s `line`)."""
    plan_id = args.get("plan_id")
    if plan_id is None:
        return None
    flag = catalog.switch_of(entry)
    answer = api.plan_checked(plan_id, f"{command} {flag}" if flag else command)
    return None if answer.get("ok") else envelope.from_answer(command, answer)


def _checks_first(entry: Entry) -> bool:
    """Whether the engine's check before the job (`prejob_<method>`) answers before the confirmation even for a write
    with no dry run: `tools rollback` with nothing to go back to and `login sign-out` with no login saved are refused
    before `--yes` is asked. `run` then resolves the arguments first (the check needs them) instead of asking at once."""
    return entry.kind in ("J", "RJ", "B") and hasattr(bind.CliApi, f"prejob_{entry.method}")


def _prejob(entry: Entry, command: str, kwargs: Mapping, api) -> tuple[dict | None, bool]:
    """`(the answer, asks)` of a write that the engine decides before it starts (design §6.3): a method
    `prejob_<method>` on the api (`CliApi.prejob_start_sync`) answers what the method would refuse, changing nothing, and a
    refusal is the command's answer at once: no job record, no worker, no plan (the window's refusal starts no job
    either), and so is a `nothing` (the write would change nothing: `ok` with the check's words, `login sign-out` of a
    login that is not saved). The answer is None when the entry has no check, or its check passes: the job then starts, and the worker
    asks the method itself. `asks`: whether the window would ask the person before it (`setup music`: the check's
    `asks`); true when the check says nothing of it or there is none, so `needs_yes` alone decides."""
    check = getattr(api, f"prejob_{entry.method}", None)
    if check is None:
        return None, True
    answer = check(**{k: v for k, v in kwargs.items() if k in parameters_of(entry.method)})
    if not answer.get("ok"):
        return envelope.from_answer(command, answer), True
    if nothing := answer.get("nothing"):  # a write that would change nothing is `ok` at once: no question, no job record
        return envelope.envelope(command, "ok", message=nothing["message"], data=nothing.get("data") or {}), False
    return None, answer.get("asks", True)


def worker_argv(job_id: str) -> list[str]:
    """The command that starts the worker of `job_id`: the checkout's Python with `-m discjockey`, or, in the built
    app, the app's own program (`sys.executable`; the `-m` form does not exist in a frozen app, and `app_main` sends
    every argument it does not know to the command line)."""
    if tools.is_frozen():
        return [sys.executable, "job", "_worker", job_id]
    return [sys.executable, "-m", "discjockey", "job", "_worker", job_id]


def spawn_worker(files: registry.JobFiles, argv: list[str] | None = None,
                 secrets: Mapping[str, str] | None = None) -> subprocess.Popen:
    """Starts the worker of a created job, detached: a new session (nothing the client's terminal does reaches it),
    stdout to /dev/null, stderr to the job's `log.txt`. Its stdin is /dev/null, or, for a job with `secrets` (the password
    of `login qobuz`), a pipe that gets them as one JSON object and is closed: the only way a secret reaches a worker (never
    its argv, its environment or a file). The worker gets the descriptor of the creator's `alive` claim, so the job is never without the lock (the registry's handoff), and finds the registry through
    `DISCJOCKEY_SUPPORT`, which the spawner sets to the folder the job lives in (everything else it reads from
    `state.json`). The caller lets go of its own claim afterwards (`files.release_claim()`)."""
    fd = files.claim()
    env = {**os.environ, worker.ALIVE_FD_ENV: str(fd), bind.SUPPORT_ENV: str(files.dir.parent.parent)}
    with open(files.dir / "log.txt", "ab") as log:
        process = subprocess.Popen(argv or worker_argv(files.id), start_new_session=True,
                                   stdin=subprocess.PIPE if secrets else subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=log, pass_fds=(fd,), env=env,
                                   cwd=None if tools.is_frozen() else str(tools.program_dir()))
    if secrets:
        try:
            process.stdin.write(json.dumps(secrets).encode("utf-8"))
            process.stdin.close()
        except OSError:  # the worker is gone before it read them: the caller's "could not be started" branch
            process.kill()
            process.wait()
            raise
    _children[:] = [c for c in _children if c.poll() is None]
    _children.append(process)
    return process


def _reap(process: subprocess.Popen, reader: registry.JobFiles) -> None:
    """A worker whose job has ended is just exiting: wait for it, so nothing of it is left behind. One that still runs
    is left alone."""
    if reader.state().get("status") in ("done", "lost"):
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            pass


def start_job(entry: Entry, kwargs: Mapping, command: str, flags: Flags, *,
              argv: Callable[[str], list[str]] | None = None) -> dict:
    """A write job from the terminal (design §6.3): the roots as this process sees them, the job in the registry
    (`queued`, claimed), the worker started and handed the claim, then the first answer: the job's own envelope when
    it has ended, else `running` (exit 8) with its id (or, with --detach, `ok`). The first stderr line names the job. Killing this process afterwards never touches the worker."""
    here = bind.resolved()
    if entry.kind == "J":  # a write: its lock file exists before it starts, so a reader of rekordbox holds something
        rb_lock.ensure(here.support)
    place = locate()
    roots = {"music": str(here.paths.root) if here.paths is not None else str(here.music_folder) if here.music_folder else None,
             "support": str(here.support), "rekordbox": str(place.db.parent) if place is not None else None,
             "rekordbox_share": str(place.share) if place is not None else None, "sandbox": None}
    reg = registry.Registry(here.support)
    reg.prune(datetime.now())
    secrets = {name: kwargs[name] for name in catalog.SECRET_PARAMS.get(entry.method, ()) if name in kwargs}
    files = reg.create(entry.method, command, catalog.public_args(entry.method, {**entry.match, **kwargs}), "terminal", roots)
    files.update(method=entry.method, wait_busy=flags.wait_busy, library_lock=False)  # queued: it holds nothing; `Jobs._work` says so once it holds the library
    files.flush()
    print(follow.first_line(files.id), file=sys.stderr, flush=True)  # before anything else: a killed call keeps the id
    try:
        process = spawn_worker(files, argv(files.id) if argv else None, secrets or None)
    except OSError as e:
        files.write_result(envelope.problem(command, "failed", "crashed", f"The job could not be started: {e}.",
                                            job=files.id))
        files.update(status="done", ended=datetime.now().astimezone().isoformat(timespec="seconds"))
        files.release_claim()
        return files.result()
    finally:
        files.release_claim()
    reader = reg.get(files.id)
    answer = follow.attach(reader, command, flags)
    _reap(process, reader)
    return answer


def choose(entries: list[Entry], flags: Flags, args: Mapping | None = None) -> Entry:
    """The entry of a noun-verb command that runs: the write when there is one (its `--dry-run` runs the entry's
    `dry_run` method), else the read. A command that dispatches by id kind (`catalog.BY_ID_KIND`: `batch undo`) runs the
    entry of the typed id's kind. A command with a switch (`catalog.SWITCHES`) runs the switch's entry with its flag, else
    the command's other write. A command whose rows name their service (`Entry.match`: `login skip`) runs the row the typed
    service word picks (`parser.matched_entry`). Raises `UsageError`."""
    command = " ".join(entries[0].command)
    if command in catalog.SWITCHES:
        return _by_switch(entries, command, flags, args or {})
    if command in catalog.BY_ID_KIND and args:
        return _by_id_kind(entries, command, args)
    if (key := catalog.match_key(entries[0].command)) is not None and args and args.get(key) is not None:
        return matched_entry(entries[0].command, str(args[key]))  # the service word picks the row (`login skip qobuz`)
    return catalog.primary(entries)


def _by_switch(entries: list[Entry], command: str, flags: Flags, args: Mapping) -> Entry:
    """The entry of a command with a switch (`sync run`, `duplicate keep`): with the switch its own entry, which takes none
    of the words the other entry has (a flag is never ignored, design §2.2: `sync run --auto-upgrade-only` takes no action
    ids and no `--how-many`, `duplicate keep --all` no file); without it the other entry, whose `--dry-run` is `sync
    plan`'s answer and so takes none of the words that choose what to run."""
    switch_method = catalog.SWITCHES[command][1]
    if flags.switch:
        entry = next(e for e in entries if e.method == switch_method)
        takes = catalog.effective_params(entry, signature_of(entry.method))
        if any(value not in (None, [], "") and name not in takes for name, value in args.items()):
            raise UsageError(SWITCH_WORDS[command], "conflicting_flags")
        return entry
    if command == "sync run" and flags.dry_run and (
            args.get("selected") or args.get("plan_id") is not None or args.get("how_many") is not None):
        raise UsageError(SYNC_DRY_RUN_WORDS, "conflicting_flags")
    return catalog.primary([e for e in entries if e.method != switch_method])


def _by_id_kind(entries: list[Entry], command: str, args: Mapping) -> Entry:
    """The write of `command` whose positional resolves the kind of the id typed (the catalogue's rows): `batch undo
    aiff:<n>` is `batch_undo`, `batch undo moves:<n>` is `undo_moves`."""
    name = catalog.BY_ID_KIND[command][0]
    try:
        kind = ids.parse(str(args[name]), ids.BATCH_KINDS).kind
    except ids.BadId as e:  # the same words `resolve` gives a bad batch id
        raise UsageError(e.message, e.reason) from None
    rows = [e for e in catalog.ENTRIES if e.command == entries[0].command and name in e.params
            and e.params[name].resolve == kind]
    return catalog.primary(rows) if rows else catalog.primary(entries)


_MISSING = object()


def _fixed_value(args: Mapping, key: str) -> tuple[bool, object]:
    """Whether `args` gives the fixed key `key` and what it is. A dotted key (`op.op`) is read inside the dict argument
    it names, if that is a dict."""
    head, _, inner = key.partition(".")
    value = args.get(head, _MISSING)
    if inner and value is not _MISSING:
        value = value.get(inner, _MISSING) if isinstance(value, Mapping) else _MISSING
    return value is not _MISSING, None if value is _MISSING else value


def _fixed_holds(entry: Entry, args: Mapping, key: str, parameters: Mapping) -> bool:
    """Whether the entry's fixed value of `key` is the one `args` says, or, when `args` leaves the key out, the
    parameter's default (`refresh`'s `auto: False` works without naming it)."""
    given, value = _fixed_value(args, key)
    if given:
        return value == entry.fixed[key]
    parameter = parameters.get(key)
    return parameter is not None and parameter.default is not parameter.empty and parameter.default == entry.fixed[key]


def _pick(entries: list[Entry], args: Mapping) -> Entry | None:
    """The entry of a method that the arguments name: every fixed value present and equal (or left out where it is the
    parameter's default); the one with the most fixed values, else the first without any (`upgrade` with `mode:
    discard` is `upgrade discard`, else `upgrade apply`). None when every entry fixes a value the arguments leave out
    or differ in (`never_download` without `never`). No method has both an entry without `fixed` and one whose fixed
    values all equal their defaults: that one would shadow the plain entry (a test pins it)."""
    parameters = parameters_of(entries[0].method)
    matching = [e for e in entries if e.fixed and all(_fixed_holds(e, args, k, parameters) for k in e.fixed)]
    if matching:
        return max(matching, key=lambda e: len(e.fixed))
    return next((e for e in entries if not e.fixed), None)


def _pick_failed(method: str, entries: list[Entry], args: Mapping) -> str:
    """Why no entry of `method` is picked, in words: the fixed keys that are missing and that no entry has as its
    default ("needs ... with one of the values it takes"); else each given key whose value no entry takes, saying the
    value it was given and the ones it takes (and what to do instead, `FIXED_HINTS`); else every fixed
    key (they only fit together)."""
    parameters = parameters_of(method)
    keys = sorted({k for e in entries for k in e.fixed})
    holds = lambda k: any(k in e.fixed and _fixed_holds(e, args, k, parameters) for e in entries)  # noqa: E731
    missing = [k for k in keys if not _fixed_value(args, k)[0] and not holds(k)]
    given = [k for k in keys if _fixed_value(args, k)[0] and not holds(k)]
    if missing or not given:
        return FIXED_NEEDS_WORDS.format(method=method, keys=", ".join(missing or keys))
    said = []
    for k in given:
        takes = sorted({json.dumps(e.fixed[k]) for e in entries if k in e.fixed})
        said.append(" ".join(filter(None, (FIXED_GIVEN_WORDS.format(
            method=method, key=k, given=json.dumps(_fixed_value(args, k)[1]), takes=" or ".join(takes)),
            FIXED_HINTS.get((method, k))))))
    return " ".join(said)


def run_method(method: str, args: object, flags: Flags, *, password: str | Callable[[], str] | None = None, api=None) -> dict:
    """`call <method>`: the bridge's method name and arguments (`docs/hub-bridge-contract.md`), run through the entry
    they name. `password` is what came on stdin with `--password-stdin`, or a function that reads it: it is called only
    once every refusal that needs no password is behind (so a person is not asked for a password for a line that
    is refused anyway), and what it answers goes to the method's secret parameter."""
    entries = catalog.by_method(method)
    if not entries:
        return envelope.usage("call", f"There is no method called {method}.")
    if method in catalog.WINDOW_ONLY:
        return envelope.usage("call", f"{method} is not offered: {WINDOW_WORDS[catalog.WINDOW_ONLY[method]]}.")
    if method in catalog.DROPPED:
        return envelope.usage("call", f"{method} is not offered: the command line does not have it.")
    if not isinstance(args, Mapping):
        return envelope.usage("call", "--args must be a JSON object of the method's arguments.")
    secret_names = {name for e in entries for name, a in e.params.items() if a.secret}
    if given := sorted(secret_names & set(args)):
        return envelope.problem("call", "refused", "refused",
                                f"{given[0]} is never taken from --args. Send it on stdin with --password-stdin.")
    if password is not None and not secret_names:
        return envelope.usage("call", f"{method} takes no password.")
    entry = _pick(entries, args)
    if entry is None:
        return envelope.usage("call", _pick_failed(method, entries, args))
    command = command_of(entry)
    if entry.planned:
        return envelope.usage(command, NOT_BUILT.format(command=command))
    parameters = parameters_of(method)
    if unknown := sorted(set(args) - set(parameters)):
        return envelope.usage(command, f"{method} has no argument {unknown[0]}: its arguments are "
                                       f"{', '.join(parameters) or 'none'}.")
    needed = [n for n, p in parameters.items() if p.default is p.empty and n not in entry.fixed
              and n not in args and not (password is not None and n in secret_names)]
    if needed:
        return envelope.usage(command, f"{method} needs {', '.join(needed)}.")
    if callable(password):
        try:
            password = password()
        except SecretStopped:
            return envelope.problem("call", "stopped", "stop")
    kwargs = {**args, **({name: password for name in secret_names} if password is not None else {})}
    return run(entry, kwargs, flags, api=api, exact=True)


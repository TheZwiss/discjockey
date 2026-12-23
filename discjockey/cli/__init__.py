"""Discjockey's command line (issue 39): `main(argv)` is the one entry (`discjockey/__main__.py` and
`discjockey/app_main.py` call it). The parser is generated from the catalogue (`parser.py`); every built command runs
through `call.run`, which calls a `HubApi` method (`bind.py`, headless) and wraps its answer in the envelope
(`envelope.py`): with `--json` stdout holds exactly that object, also for a usage error and a crash, and the exit code
is the outcome's (`hub/outcomes.py` `EXIT`). Without `--json` the answer is a text page (`render/`), notices and
problems go to stderr. Every line is read by that parser (the old command line, `setup` and `legacy.py`, is gone:
`parser.MOVED` says where its words went); no argument, or only `--json`, is `help`; any other line without a command
word was the bare sync and answers where it went (`parser.SYNC_MOVED_WORDS`). Imports yt-dlp through the engine: only after
`tools.activate()`."""
from __future__ import annotations

import json
import shlex
import sys
import traceback

from ..hub.outcomes import REASONS
from ..hub.shapes.todo import AiffBatchResult
from . import call, envelope, housekeeping, parser
from .parser import APP_OPEN, HOUSEKEEPING, Flags, UsageError
from . import render
from .render import layout


def _page_data(env: dict, verbose: bool) -> dict:
    """What the page of `env` prints. A batch job that failed before its batch began carries the batch that never was
    (`AiffBatchResult`, for the `end` the window reads): the message says all of it, so without `--verbose` its page
    leaves those fields out."""
    data = env["data"] or {}
    if verbose or env["outcome"] == "ok" or "end" not in data or data.get("results") or data.get("recovered"):
        return data
    return {key: value for key, value in data.items() if key not in AiffBatchResult.__annotations__}


def render_text(env: dict, flags: Flags, *, color: bool = False) -> str:
    """The text of an answer: its `data` as the command's page (a hand page, else the generic one), under the message
    when it worked (a problem's message goes to stderr)."""
    message = env["message"] if env["outcome"] == "ok" else None
    page = render.page_for(env["command"], flags.dry_run)(_page_data(env, flags.verbose), message=message,
                                                          verbose=flags.verbose, limit=flags.limit, offset=flags.offset)
    return layout.render(page, color=color)


def notices(env: dict) -> list[str]:
    """What goes to stderr besides the page: a problem's message, the steps only the person can do, what to run next."""
    lines = []
    if env["outcome"] != "ok":
        lines.append(env["message"] or (REASONS[env["reason"]].text if env["reason"] else env["outcome"]))
    lines += [f"{envelope.YOUR_TURN}{step['say']}" + (f" Then: {step['then']}" if step.get("then") else "")
              for step in env["person_steps"]]
    lines += [f"Next: {n['run']}" + (f"  ({n['why']})" if n.get("why") else "") for n in env["next"]]
    return lines


def runnable(env: dict) -> dict:
    """The envelope with every command it names as a full command line: the engine writes `sync read`, `check done t1`,
    and `next[].run` / `person_steps[].then` start with this program's path (quoted where it holds a space) so each
    pastes into a shell as it stands. A `then` of None (run the same command again) stays None. `data` is left alone."""
    path = housekeeping.command_path()
    prefix = shlex.quote(path)

    def full(command: str | None) -> str | None:
        if not command or any(command == p or command.startswith(p + " ") for p in (prefix, path)):
            return command
        return f"{prefix} {command}"

    return {**env, "next": [{**n, "run": full(n.get("run"))} for n in env["next"]],
            "person_steps": [{**s, "then": full(s.get("then"))} for s in env["person_steps"]]}


def emit(env: dict, flags: Flags) -> int:
    """Prints the answer (one JSON object with `--json`, else the page and the notices) and returns the exit code."""
    env = runnable(env)
    if flags.json or flags.jsonl:  # `--jsonl`: the events came before, the envelope is the last line
        print(json.dumps(env, ensure_ascii=False), flush=True)
        return envelope.exit_code(env)
    if env["outcome"] == "ok" or env["data"]:
        text = render_text(env, flags, color=layout.use_color(sys.stdout, no_color=flags.no_color))
        if text:
            print(text)
    for line in notices(env):
        print(line, file=sys.stderr)
    return envelope.exit_code(env)


def _run(argv: list[str]) -> int:
    flags = Flags(json="--json" in argv, jsonl="--jsonl" in argv)  # what a usage error needs before the line is read
    words = parser.words_of(argv)
    command = " ".join(words[:2])
    try:
        parsed = parser.parse(argv)
        flags, command = parsed.flags, " ".join(parsed.command)
        if parsed.command == APP_OPEN:
            if (env := call.refuse_job_flags(flags, command)) is not None:
                return emit(env, flags)
            return housekeeping.open_app()  # the window is the answer; nothing is printed
        if parsed.command in HOUSEKEEPING:
            env = housekeeping.run(parsed)
        else:
            env = call.run(call.choose(parsed.entries, flags, parsed.args), parsed.args, flags, missing=parsed.missing)
    except UsageError as e:
        path = shlex.quote(housekeeping.command_path())  # a line a shell can take
        env = envelope.usage(command, e.message, e.reason, [{"run": f"{path} {line}", "why": why} for line, why in e.next_lines])
    except Exception:  # noqa: BLE001 - `--json` always ends with one object; a bug is a failed answer
        if flags.verbose:
            traceback.print_exc()
        env = envelope.crashed(command)
    return emit(call.yes_next(argv, env), flags)


WORKER = ["job", "_worker"]  # the hidden command a job's worker process runs (cli/worker.py); not in `help`, not parsed


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:2] == WORKER:
        from . import worker
        return worker.main(argv[2:])
    others = [a for a in argv if a != "--json"]
    if others in ([], ["--help"], ["-h"]):  # no argument or the usual first probe: the short list (T12)
        argv = ["help", *(a for a in argv if a == "--json")]
    elif {"--help", "-h"} & set(argv):  # `upgrade --help`, `upgrade apply -h`: the help of that word or command
        rest = [a for a in argv if a not in ("--help", "-h")]
        argv = ["help", *parser.words_of(rest), *(["--json"] if "--json" in argv else [])]
    return _run(argv)

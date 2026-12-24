"""T1, catalogue <-> bridge (issue 39, design §13): every @bridge method of HubApi has an entry, every entry names a
method, every parameter has a word, window-only and dropped rows are what the design says."""
import inspect
import re
import typing
from dataclasses import replace
from pathlib import Path

import pytest

from discjockey.cli.housekeeping import WRITES
from discjockey.hub import catalog, shapes
from discjockey.hub.api import NO_PLAN_COMMANDS, CliApi, HubApi
from discjockey.hub.catalog import Arg, Entry

# The ceiling of entries that may still be `planned` (their command not built). Nothing may raise it. Phase 4 is
# finished: no row is planned.
PLANNED_CEILING = 0
# The phases that are finished: no row may be planned for one of them.
FINISHED_PHASES = 4

CLI_FIRST = {"freshness", "resolve", "find_tracks", "rekordbox_preview", "batches", "batch_detail", "history", "doctor", "status_view", "rekordbox_match", "library_superseded", "select_listing",
             "batch_undo_preview", "result_words", "fill_facts", "facts_preview", "auto_upgrade_preview", "auto_upgrade_run", "settings_view",
             "rekordbox_backups", "rekordbox_restore", "rekordbox_restore_preview", "keep_preview",
             "add_file_preview", "reject_preview", "use_preview"}


def bridge_methods() -> dict[str, inspect.Signature]:
    return {name: inspect.signature(fn.__wrapped__) for name, fn in vars(HubApi).items()
            if getattr(fn, "is_bridge", False)}


BRIDGE = bridge_methods()
EXISTING = [e for e in catalog.ENTRIES if not e.cli_first]


def test_the_bridge_has_102_methods_and_each_has_an_entry():
    # a dropped method (kind `dropped`) keeps its row for the command line's refusal; the bridge has none of them
    assert len(BRIDGE) == 102
    assert not set(BRIDGE) & catalog.DROPPED
    assert set(BRIDGE) == {e.method for e in EXISTING if e.kind != "dropped"}


def test_an_entry_names_no_method_the_bridge_lacks():
    for e in EXISTING:
        assert e.kind == "dropped" or e.method in BRIDGE, e
    for e in catalog.ENTRIES:
        if e.cli_first:
            # a method that does not exist yet is planned until its group builds it
            assert e.planned or hasattr(CliApi, e.method), e


def test_the_cli_first_methods_are_the_listed_ones():
    assert {e.method for e in catalog.ENTRIES if e.cli_first} == CLI_FIRST


def test_a_cli_first_method_exists_exactly_when_its_entry_is_built():
    # the window's HubApi has none of them: pywebview would hand them to the page
    assert not any(getattr(getattr(HubApi, n, None), "is_cli_first", False) for n in dir(HubApi))
    for e in catalog.ENTRIES:
        if e.cli_first:
            method = getattr(CliApi, e.method, None)
            assert (method is not None) == (e.planned is None), e
            if method is not None:
                assert getattr(method, "is_cli_first", False) and not getattr(method, "is_bridge", False), e


def test_window_only_and_dropped():
    assert catalog.WINDOW_ONLY == {"pick_folder": "native_dialog", "quit": "closes_window", "retry_music_folder": "binds_folder"}
    assert set(catalog.WINDOW_ONLY.values()) <= catalog.WINDOW_ONLY_REASONS
    assert catalog.DROPPED == {"media_url", "select", "setup_check_account"}
    assert {e.method for e in EXISTING if e.kind == "W"} == set(catalog.WINDOW_ONLY)
    assert {e.method for e in EXISTING if e.kind == "dropped"} == catalog.DROPPED
    for e in catalog.ENTRIES:
        if e.kind in ("W", "dropped"):
            assert e.command == () and e.planned is None


def effective(entry: Entry) -> dict[str, Arg]:
    return catalog.effective_params(entry, BRIDGE[entry.method])


def typed_dict_parameters() -> set[tuple[str, str]]:
    """Every (bridge method, parameter) whose annotation names a TypedDict."""
    return {(name, pname) for name, signature in BRIDGE.items() for pname, p in signature.parameters.items()
            if catalog.typed_dict_of(p.annotation)}


@pytest.mark.parametrize("entry", [e for e in EXISTING if e.kind not in ("W", "dropped")],
                         ids=lambda e: f"{e.method}:{' '.join(e.command)}")
def test_every_parameter_has_a_flag_or_positional_or_fixed_value(entry):
    signature = BRIDGE[entry.method]
    names = set(signature.parameters) - {"self"}
    heads = catalog.head_of
    assert {heads(n) for n in entry.params} <= names, "an override names a parameter the method does not have"
    assert {heads(n) for n in entry.fixed} <= names, "a fixed value names a parameter the method does not have"
    assert not set(entry.params) & set(entry.fixed)
    assert set(entry.without) <= names, "a left-out parameter is not one the method has"
    assert not set(entry.without) & (set(entry.params) | set(entry.fixed))
    for name in (*entry.params, *entry.fixed):  # a dotted name is a key of a TypedDict parameter
        if "." in name:
            assert catalog.key_of(name) in catalog.typed_dict_keys(signature.parameters[heads(name)].annotation), name
    words = effective(entry)
    assert {heads(n) for n in words} | {heads(n) for n in entry.fixed} | set(entry.without) == names
    # a planned entry's words are its group's to write; an entry with no command takes its TypedDict whole (`call --args`)
    whole_ok = not entry.command or entry.planned
    for name, arg in words.items():
        annotation = signature.parameters[heads(name)].annotation
        if "." not in name and catalog.typed_dict_of(annotation) and not arg.resolve:
            assert whole_ok, f"{name} is a TypedDict: the command takes its keys as {name}.<key>"
            continue
        assert arg.flag or arg.positional or arg.resolve, f"{name} has no word and nothing builds it"
        if arg.flag:
            assert arg.flag.startswith("--") and arg.flag == arg.flag.lower()
        if arg.type in ("dict", "list") and not arg.positional:
            assert arg.resolve, f"{name} is a {arg.type} nothing builds"
        if "." not in name and str(annotation).split("|")[0].strip() == "dict":
            assert name in entry.params and arg.resolve, f"the dict {name} needs its entry to say how it is built"
    if entry.command and not entry.planned:
        for method, pname in typed_dict_parameters():
            if method == entry.method:
                assert any(heads(n) == pname and "." in n for n in (*entry.params, *entry.fixed)), (
                    f"{pname} is a TypedDict: a command maps it through at least one {pname}.<key>")
    flags = [a.flag for a in words.values() if a.flag]
    assert len(flags) == len(set(flags)), "two parameters share a flag"
    assert catalog.LOCKS and entry.locks <= set(catalog.LOCKS)


def test_a_dict_parameters_typeddict_keys_are_mapped():
    class Scope(typing.TypedDict):
        kind: str
        tracks: list

    assert catalog.typed_dict_keys(Scope) == {"kind", "tracks"}
    assert catalog.typed_dict_keys(dict) == frozenset()
    op_keys = {"op", "url", "playlist", "folder", "at", "to", "off", "file"}
    assert catalog.typed_dict_keys("PlaylistOp | None") == op_keys
    assert catalog.typed_dict_keys("shapes.PlaylistOp | None") == op_keys
    assert catalog.typed_dict_keys("SaveFiles | None") == {"choice", "renames", "moves", "no_rename", "no_moves"}  # a functional TypedDict
    assert catalog.typed_dict_keys("dict | None") == frozenset() == catalog.typed_dict_keys("NoShape")
    assert catalog.typed_dict_of("list | None") is None and catalog.typed_dict_of("Scope | None") is None
    assert catalog._type_of("PlaylistOp | None") == "dict" and catalog._type_of(Scope) == "dict"
    # the bridge's TypedDict parameters: when a method gets one, its entries map its keys as "<param>.<key>"
    assert typed_dict_parameters() == {("save_playlists", "op"), ("save_playlists", "files"), ("preview_playlist_change", "op"),
                                         ("preview_playlist_change", "files")}
    for method, pname in typed_dict_parameters():
        keys = catalog.typed_dict_keys(BRIDGE[method].parameters[pname].annotation)
        commands = [e for e in catalog.by_method(method) if e.command and not e.planned]
        if not commands:
            continue  # no command of the method is built yet: nothing offered to compare
        offered = {catalog.key_of(n) for e in commands for n in (*e.params, *e.fixed) if catalog.head_of(n) == pname and "." in n}
        assert offered == keys, (method, pname)


def test_the_words_of_an_entry_with_a_typeddict_parameter_come_at_its_place_in_the_signature():
    """`effective_params`: each dotted `params` key in the entry's order at the parameter's place, never the parameter
    itself; `fixed` dotted keys are not words; a TypedDict parameter without dotted keys keeps its whole-dict word."""
    entry = catalog._e("save_playlists", "playlist test", "J", built=True, fixed={"op.op": "rename", "lines": None}, params={
        "op.playlist": catalog._positional(), "op.folder": catalog._positional(),
        "files.choice": Arg("--files"), "loaded_version": Arg("--if-version")})
    words = effective(entry)
    assert list(words) == ["loaded_version", "files.choice", "op.playlist", "op.folder", "plan_id"]
    plain = catalog._e("save_playlists", "playlist test", "J", built=True, fixed={"lines": None})
    assert list(effective(plain)) == ["loaded_version", "files", "op", "plan_id"]
    assert effective(plain)["op"] == Arg(type="dict")
    keyless = catalog._e("preview_playlist_change", "", "R", built=True, fixed={"op.op": "add"})
    assert list(effective(keyless)) == ["lines", "read_unread", "files"]  # `op` is named through fixed keys alone: no word


def test_required_is_the_entrys_word_or_a_parameter_without_a_default():
    signature = BRIDGE["save_playlists"]
    assert catalog.required("op.playlist", catalog._positional(), signature)
    assert not catalog.required("op.playlist", catalog._positional(many=True), signature)
    assert not catalog.required("op.at", Arg("--at", type="int"), signature)
    assert catalog.required("op.to", Arg("--to", type="int", required=True), signature)
    assert not catalog.required("lines", Arg(positional=True), signature)  # a plain name: its parameter has a default
    assert catalog.required("lines", Arg("--lines", required=True), signature)
    assert catalog.required("limit", Arg(positional=True), BRIDGE["limits_what_if"])  # no default


def test_no_method_has_both_a_plain_entry_and_one_whose_fixed_values_are_their_defaults():
    """`call._pick` lets a fixed value that is its parameter's default go unsaid: such an entry would shadow a plain one."""
    for method in {e.method for e in catalog.ENTRIES}:
        entries = catalog.by_method(method)
        if method not in BRIDGE or not any(not e.fixed for e in entries):
            continue
        parameters = BRIDGE[method].parameters
        for e in entries:
            assert not (e.fixed and all(k in parameters and parameters[k].default == v for k, v in e.fixed.items())), (
                f"{method} {e.command}: its fixed values are all defaults and the method has a plain entry")


def test_flags_are_made_from_the_signature():
    flags = {e.method: effective(e) for e in EXISTING if e.method in ("limits_what_if", "refresh", "todo", "library")}
    assert flags["limits_what_if"]["extra_today"].flag == "--extra-today"
    assert flags["limits_what_if"]["limit"].positional
    assert catalog.generated_arg("auto", BRIDGE["refresh"].parameters["auto"]).flag == "--auto"
    assert "auto" not in flags["refresh"]  # `sync read` fixes it: the window's own read is the one that says auto
    todo = effective(catalog.by_method("todo")[0])
    assert todo["filter"].flag == "--group" and todo["show_hidden"].flag == "--hidden"
    library = effective(catalog.by_method("library")[0])
    assert (library["view"].flag, library["query"].flag, library["filter"].flag) == ("--in", "--search", "--quality")
    assert library["view"].resolve == "collection"
    # a trailing _id is dropped, a list is a positional that takes many
    sig = inspect.signature(lambda plan_id=None, track_ids=(): None)
    assert catalog.generated_arg("plan_id", sig.parameters["plan_id"]).flag == "--plan"
    arg = catalog.generated_arg("track_ids", inspect.Parameter("track_ids", 1, annotation="list[str]"))
    assert arg.positional and arg.many and arg.resolve == "track"


def test_fixed_values_make_the_commands_of_one_method():
    never = {e.command: e.fixed for e in catalog.by_method("never_download")}
    assert never == {("track", "never"): {"never": True}, ("track", "download"): {"never": False}}
    todo = {e.command: e.fixed for e in catalog.by_method("todo")}
    assert todo[("upgrade", "list")] == {"filter": "upgrade_ready"}
    assert todo[("check", "list")] == {"filter": "rekordbox_check"}


def test_the_password_is_secret_and_only_it():
    secrets = [(e.method, n) for e in catalog.ENTRIES for n, a in e.params.items() if a.secret]
    assert secrets == [("setup_qobuz_login", "password")]


def test_dry_runs_name_a_method_that_exists_or_is_planned():
    known = set(BRIDGE) | CLI_FIRST
    for e in catalog.ENTRIES:
        if e.dry_run:
            assert e.dry_run in known, e


def test_every_read_with_a_command_has_an_example_that_starts_with_it():
    for e in EXISTING:
        if e.kind == "R" and e.command:
            assert e.example, f"{e.method} {e.command} has no example"
            assert e.example.startswith(" ".join(e.command)), e.example
        assert e.schema == shapes.ANSWERS.get(e.method), e


def test_the_entries_are_well_formed():
    seen = set()
    for e in catalog.ENTRIES:
        assert e.kind in ("R", "RJ", "J", "J-control", "B", "W", "dropped"), e
        key = (e.method, e.command, e.cli_first, repr(sorted(e.fixed.items(), key=str)))  # a fixed value may be a list
        assert key not in seen, e
        seen.add(key)
        assert e.planned is None or re.fullmatch(r"phase (\d): V\1\.\d+[a-z]?", e.planned), e
    assert {("help",), ("where",), ("app", "open"), ("call",)} <= set(catalog.HOUSEKEEPING)


def test_a_switch_runs_a_method_that_is_an_entry_of_its_command():
    for command, (flag, method) in catalog.SWITCHES.items():
        entry = catalog.entry_of(method, command)
        assert entry is not None and not entry.planned and flag.startswith("--"), (command, method)
        assert catalog.switch_of(entry) == flag
        others = [e for e in catalog.ENTRIES if e.command == tuple(command.split()) and e is not entry and e.kind == "J"]
        assert others and all(catalog.switch_of(e) is None for e in others), command


def test_no_read_job_names_pages():
    """The worker never pages a read job (`call.paged` leaves an answer of an entry without `pages` as it is, `page` null,
    as for every R without `pages`): a read job that names `pages` would promise a page nobody cuts."""
    assert [e for e in catalog.ENTRIES if e.kind == "RJ" and e.pages] == []


def test_the_planned_count_only_shrinks():
    planned = [e for e in catalog.ENTRIES if e.planned]
    assert len(planned) <= PLANNED_CEILING, f"{len(planned)} planned entries"


def test_no_entry_is_planned_for_a_finished_phase():
    late = [e for e in catalog.ENTRIES if e.planned and int(e.planned[len("phase "):][0]) <= FINISHED_PHASES]
    assert not late, late


def _list_field(shape: str, path: str) -> dict | None:
    """The definition of the property at the dotted `path` of the shape `shape` (a nested one: through its `$ref`s)."""
    definition = shapes.DEFAULT.definition(shape)
    field: dict | None = None
    for part in path.split("."):
        field = definition["properties"].get(part)
        if field is None:
            return None
        ref = field.get("$ref") or (field.get("anyOf") or [{}])[0].get("$ref")
        if ref:
            definition = shapes.DEFAULT.definition(ref.rsplit("/", 1)[-1])
    return field


def _item_shape(field: dict) -> str:
    return field["items"]["$ref"].rsplit("/", 1)[-1]


def test_pages_names_a_list_of_the_answer_of_a_read():
    paged = [e for e in catalog.ENTRIES if e.pages]
    assert {(e.method, e.pages) for e in paged} == {("library", "rows"), ("runs", "runs"), ("batches", "batches"), ("history", "entries"),
                                                      ("rekordbox_match", "entries"), ("library_superseded", "files"),
                                                      ("tidy_preview", "rows"), ("undo_preview", "rows"), ("keep_preview", "moves"),
                                                      ("preview_playlist_change", "tidy.rows")}
    for e in paged:
        assert e.kind == "R" and e.planned is None, e  # a page is cut where the answer is whole: a read that answers at once
        assert e.schema, f"{e.method} has no shape: its list cannot be checked"
        field = _list_field(e.schema, e.pages)
        assert field is not None and field.get("type") == "array", (e.method, e.pages)


def test_a_dry_run_pages_the_lists_that_hold_the_same_files_by_key():
    """A dry run with `PAGED_WITH` lists (`tidy_preview`, `preview_playlist_change`) names, for the paged list and each
    list that rides on it, a list of a shape that has `key`: the match is by key (`undo_preview` has none to match)."""
    for method, paths in catalog.PAGED_WITH.items():
        (entry,) = catalog.by_method(method)
        assert entry.pages, method  # a list rides on a paged one
        assert "key" in shapes.DEFAULT.definition(_item_shape(_list_field(entry.schema, entry.pages)))["properties"], method
        for path in paths:
            field = _list_field(entry.schema, path)
            assert field is not None and field.get("type") == "array", (method, path)
            assert "key" in shapes.DEFAULT.definition(_item_shape(field))["properties"], (method, path)


def test_a_write_pages_its_dry_runs_list():
    assert catalog.dry_pages(catalog.entry_of("tidy_up", "tidy run")).pages == "rows"
    assert catalog.dry_pages(catalog.entry_of("undo_moves", "batch undo")).method == "undo_preview"
    assert catalog.dry_pages(catalog.entry_of("batch_undo", "batch undo")) is None  # the AIFF undo's dry run is not cut
    for op in catalog.PLAYLIST_OPS:
        assert catalog.dry_pages(catalog.entry_of("save_playlists", f"playlist {op}")).pages == "tidy.rows", op
    assert catalog.dry_pages(catalog.entry_of("library", "library list")).method == "library"  # a read pages itself
    assert catalog.dry_pages(catalog.entry_of("make_aiff", "aiff convert")) is None


def test_a_row_that_is_not_built_needs_its_label():
    with pytest.raises(ValueError):
        catalog._e("hide", "track hide", "J")
    assert catalog._e("hide", "track hide", "J", planned="phase 4: V4.6").planned == "phase 4: V4.6"
    assert catalog._e("hide", "track hide", "J", built=True).planned is None
    assert catalog._e("quit", "", "W").planned is None


def _all_built(monkeypatch):
    """Every entry as if its command were built (`planned` cleared): what the parser must still be able to make."""
    monkeypatch.setattr(catalog, "ENTRIES", tuple(replace(e, planned=None) for e in catalog.ENTRIES))


def test_the_parser_builds_with_every_planned_command_built(monkeypatch):
    """A command line that cannot be made stops every line: the rows phase 1 wrote down must not collide (the three-word
    login rows `login sign-in spotify` and `login sign-in <service>` did)."""
    from discjockey.cli import parser
    _all_built(monkeypatch)
    assert parser.build() is not None
    assert {("login", "check"), ("login", "sign-in"), ("login", "sign-out"), ("login", "skip")} <= set(parser.commands())


def test_a_command_with_several_writes_names_the_rule_that_picks_one(monkeypatch):
    """The parser takes its words from the first write of a command; the rest are reached by a rule the group that builds
    the command writes in `call.choose`. Every such command is named in `DISPATCH`, built or planned."""
    several = {}
    for e in catalog.ENTRIES:
        if e.command and e.kind not in ("R", "W", "dropped"):
            several.setdefault(" ".join(e.command), []).append(e)
    needs = {command for command, entries in several.items() if len(entries) > 1}
    assert needs <= set(catalog.DISPATCH), sorted(needs - set(catalog.DISPATCH))
    assert set(catalog.DISPATCH) <= needs, "a rule for a command that has one write only"
    assert all(catalog.DISPATCH.values())


def test_a_login_row_names_its_service_in_match_not_in_its_command():
    rows = {e.method: e for e in catalog.ENTRIES if e.command[:1] == ("login",) and e.match}
    assert {m: dict(e.match) for m, e in rows.items()} == {
        "qobuz_check_login": {"service": "qobuz"}, "setup_skip_qobuz": {"service": "qobuz"},
        "setup_spotify_login": {"service": "spotify"}, "spotify_sign_out": {"service": "spotify"},
        "setup_skip_spotify": {"service": "spotify"}}
    assert all(len(e.command) == 2 for e in rows.values())


def test_a_service_word_is_a_positional_of_its_command():
    """`login skip` has no parameter of its own, so the service word is made a required positional listing the values
    its rows name; a command whose primary entry takes the word itself (`login sign-out`) or has no rows with `match`
    gets none."""
    from discjockey.cli import parser
    entries = parser.commands()[("login", "skip")]
    words = catalog.match_params(entries, parser.signature_of(catalog.primary(entries).method))
    assert list(words) == ["service"] and words["service"] == Arg(positional=True, required=True, word="qobuz|spotify")
    for command in (("login", "sign-out"), ("sync", "run")):
        entries = parser.commands()[command]
        assert catalog.match_params(entries, parser.signature_of(catalog.primary(entries).method)) == {}, command
    assert catalog.match_words(("login", "sign-out")) == ["youtube", "soundcloud", "spotify"]
    assert catalog.match_words(("login", "skip")) == ["qobuz", "spotify"]


def test_the_service_word_picks_the_entry():
    from discjockey.cli import call, parser
    flags = parser.Flags()
    for line, method in (("login check qobuz", "qobuz_check_login"), ("login sign-out spotify", "spotify_sign_out"),
                         ("login sign-out youtube", "setup_forget_account"), ("login skip spotify", "setup_skip_spotify")):
        words = line.split()
        entries = parser.commands()[tuple(words[:2])]
        assert call.choose(entries, flags, {"service": words[2]}).method == method, line
    with pytest.raises(parser.UsageError, match="login skip takes qobuz or spotify, not youtube."):
        call.choose(parser.commands()[("login", "skip")], flags, {"service": "youtube"})
    with pytest.raises(parser.UsageError, match="login sign-out takes youtube, soundcloud or spotify, not qobuz."):
        call.choose(parser.commands()[("login", "sign-out")], flags, {"service": "qobuz"})


def test_a_planned_match_is_not_built_yet(monkeypatch):
    """A word whose row is planned says so, before any flag of another row is asked for: `login sign-in` takes
    `--browser`, which `login sign-in spotify` must not be asked for. (Phase 4 plans no row now: the Spotify row is made
    planned here.)"""
    from discjockey.cli import parser
    monkeypatch.setattr(catalog, "ENTRIES", tuple(replace(e, planned="phase 9: test") if e.method == "setup_spotify_login" else e
                                                  for e in catalog.ENTRIES))
    with pytest.raises(parser.UsageError, match=r"^login sign-in spotify is not built yet\.$"):
        parser.parse(["login", "sign-in", "spotify"])
    with pytest.raises(parser.UsageError, match=r"^login check takes qobuz, youtube or soundcloud, not spotify\.$"):
        parser.parse(["login", "check", "spotify"])


def test_matching_is_case_blind_and_a_word_of_the_row_without_match_is_taken(monkeypatch):
    from discjockey.cli import parser
    assert parser.parse(["login", "sign-out", "YouTube", "--yes"]).args == {"service": "youtube"}
    # a login command without `match` rows takes the word case-blind too; `--browser` is left as typed
    use = parser.parse(["login", "use", "YouTube", "--browser", "Chrome"]).args
    assert (use["service"], use["browser"]) == ("youtube", "Chrome")
    assert parser.parse(["login", "find", "SoundCloud"]).args["service"] == "soundcloud"
    assert catalog.match_row(("login", "sign-out"), "soundcloud").method == "setup_forget_account"
    assert catalog.match_row(("login", "sign-out"), "qobuz") is None
    assert catalog.match_row(("sync", "run"), "qobuz") is None  # a command with no `match` row picks nothing


def test_secret_arguments_never_reach_a_job_record():
    """`SECRET_PARAMS` is every `Arg(secret=True)` of the catalogue by method; `public_args` leaves those out."""
    assert catalog.SECRET_PARAMS == {"setup_qobuz_login": frozenset({"password"})}
    assert catalog.public_args("setup_qobuz_login", {"email": "a@b.c", "password": "pw"}) == {"email": "a@b.c"}
    assert catalog.public_args("hide", {"track_id": "t1", "password": "kept"}) == {"track_id": "t1", "password": "kept"}
    assert catalog.public_args(None, {}) == {}


def test_a_job_holds_the_library_by_its_own_record_else_by_the_catalogue():
    assert catalog.holds_library({"method": "hide", "library_lock": True})  # a window hide: its record says so
    assert not catalog.holds_library({"method": "rescan_library", "library_lock": False})
    assert catalog.holds_library({"method": "rescan_library"})  # a record without the field: the `locks` column
    assert not catalog.holds_library({"method": "settings_view"}) and not catalog.holds_library({})


def test_add_bought_file_takes_the_files_path_after_the_track():
    (entry,) = catalog.by_method("add_bought_file")
    assert list(entry.params) == ["track_id", "path"] and entry.params["path"].positional and entry.params["path"].type == "str"


def test_the_tidy_up_has_a_word_for_each_of_its_four_parameters():
    entry = catalog.entry_of("tidy_up", "tidy run")
    words = {k: (a.flag, a.positional, a.many, a.resolve) for k, a in effective(entry).items()}
    assert words == {"moves": (None, True, True, "file_move"), "every": ("--all", False, False, None),
                     "with_yours": ("--with-yours", False, False, None), "plan_id": ("--plan", False, False, None)}
    assert (entry.dry_run, entry.partial, entry.locks) == ("tidy_preview", frozenset(catalog.MOVES_PARTIAL), frozenset({"library"}))
    undo = catalog.entry_of("undo_moves", "batch undo")
    assert (undo.needs_yes, undo.dry_run, undo.locks) == (True, "undo_preview", frozenset({"library"}))
    assert catalog.primary([e for e in catalog.ENTRIES if " ".join(e.command) == "batch undo"]).method == "batch_undo"  # its help row keeps the AIFF undo's schema


def test_duplicate_keep_with_a_file_id_runs_keep_file_and_all_runs_keep_duplicates():
    by_method = {m: catalog.by_method(m)[0] for m in ("keep_duplicates", "keep_file")}
    assert {e.command for e in by_method.values()} == {("duplicate", "keep")} and not catalog.by_method("supersede_duplicate")
    assert "supersede_duplicate" not in BRIDGE
    assert list(by_method["keep_file"].params) == ["group_id", "file_id", "paths"]
    assert by_method["keep_file"].params["file_id"].positional and by_method["keep_file"].params["paths"].resolve == "duplicate"
    assert catalog.SWITCHES["duplicate keep"] == ("--all", "keep_duplicates")  # keep_file comes first: the parser takes its words from it
    assert catalog.primary([e for e in catalog.ENTRIES if e.command == ("duplicate", "keep")]).method == "keep_file"
    assert catalog.DISPATCH["duplicate keep"].startswith("`--all` runs keep_duplicates (SWITCHES), else keep_file")


def test_a_dry_run_read_of_a_write_has_no_command_of_its_own():
    """`limits set --dry-run` and `setup music --dry-run` run `limits_what_if` and `check_music_folder`: with a command of
    their own, the writes would get a read's paging flags (the same as `tidy_preview`)."""
    for read, write in (("limits_what_if", "save_limits"), ("check_music_folder", "set_music_folder")):
        assert [(e.command, e.kind) for e in catalog.by_method(read)] == [((), "R")]
        assert catalog.by_method(write)[0].dry_run == read and catalog.by_method(write)[0].command
    assert catalog.NO_SCAN_HINT == {"limits_what_if", "check_music_folder"}
    assert catalog.command_built("limits set") and catalog.command_built("setup music")
    assert not catalog.command_built("nothing here")


def test_a_command_that_dispatches_by_id_kind_names_a_positional_and_a_rule():
    from discjockey.hub import ids
    assert set(catalog.BY_ID_KIND) <= set(catalog.DISPATCH)
    for command, (name, forms) in catalog.BY_ID_KIND.items():
        rows = [e for e in catalog.ENTRIES if " ".join(e.command) == command and name in e.params]
        assert len(rows) >= 2 and forms in ids.FORMS
        assert {e.params[name].resolve for e in rows if e.kind in ("J", "B")} == set(ids.FORMS[forms].replace(":N", "").split("|"))


def test_every_resolve_kind_of_a_typed_word_is_one_the_api_makes_or_one_the_command_line_answers_itself():
    """What a person types (a flag or a positional) is turned into the method's argument by `HubApi.resolve`
    (`CliApi.RESOLVERS`) or, for a secret read from standard input (`stdin`), by the client (`call.CLIENT_RESOLVES`): a
    kind is one or the other, never both. (An argument with no word of its own, `aiff_scope`, is made by the engine of the
    command from other words: no resolver.)"""
    from discjockey.cli import call
    assert not set(CliApi.RESOLVERS) & call.CLIENT_RESOLVES
    for entry in catalog.ENTRIES:
        for name, arg in entry.params.items():
            if arg.resolve is None or not (arg.flag or arg.positional):
                continue
            assert arg.resolve.split(":")[0] in CliApi.RESOLVERS or arg.resolve in call.CLIENT_RESOLVES, (entry.method, name)
            assert arg.secret == (arg.resolve in call.CLIENT_RESOLVES), (entry.method, name)  # a secret is read, never looked up


def test_no_needs_yes_dry_run_stores_a_plan_so_its_next_needs_no_plan_flag():
    """`yes_next` adds `--yes` (and names the songs of a dry run that has `ids`), never `--plan`: a `needs_yes` entry whose
    dry run stored a plan would need `--plan <id>` on the line too. Today none does (the 12 rows' dry runs are `check_music_folder`, a what-if, or in
    `NO_PLAN_COMMANDS`); a new one fails here and adds its `--plan` to `yes_next`."""
    stores = [" ".join(e.command) for e in catalog.ENTRIES if not e.planned and e.needs_yes and e.dry_run
              and e.dry_run != "check_music_folder" and " ".join(e.command) not in NO_PLAN_COMMANDS]
    assert stores == []


# What a `needs_yes` command asks before it does anything (`Entry.confirm`): the sentences, pinned here once; the tests of
# the commands compare their refusal with `confirm_words` of the entry. A service's `login sign-out` is its own command.
QUESTIONS = {
    "login sign-out": "Sign out? Discjockey forgets which browser holds the login. Downloads use the free streams until "
                      "you sign in again; your browser stays signed in.",
    "login sign-out spotify": "Sign out of Spotify? Discjockey stops reading your playlists until you connect again.",
    "tools rollback": "Go back to the yt-dlp from before the last update? Use this when downloads got worse after it.",
    "setup music": "Use this folder as your music folder? Discjockey adds its folders next to any other files in it, and "
                   "your music stays where it is: to move it, move the folder in Finder first, then name the moved "
                   "folder.",
    "folder remove": "Stop watching this folder? Discjockey forgets its files; the files stay where they are.",
    "batch undo": "Undo every step this batch did? Your old files go back where they were.",
    "track undo": "Undo the last step of these tracks? Your old files go back where they were.",
    "upgrade discard": "Throw away the new versions? Your current files stay. These versions are not offered again.",
    "missing dont-want": "Don't want these songs? Discjockey forgets these songs, your answers about them and any better "
                         "version waiting for them. Playlist songs are never downloaded again; to get one back, say "
                         "`track download <track>`.",
    "track trash": "Move these files to the Trash? Discjockey forgets their songs, and playlist songs are never "
                   "downloaded again. Finder's Put Back returns a file; Discjockey then adds it as a song of your own.",
    "version reject": "None of these? The current file moves to Superseded, and the next sync searches again. Your "
                      "playlists stay as they are.",
    "rekordbox restore": "Put rekordbox's whole library back as this backup holds it? Every change made in rekordbox "
                         "since is dropped. Your library as it is now is saved first.",
}
# The `needs_yes` commands that have no question of their own and say the reason's own words. None today: a new one
# either writes its `confirm` or is named here.
SAYS_THE_REASONS_OWN_WORDS = frozenset()


def test_every_needs_yes_command_has_its_own_question():
    asked = {}
    for entry in catalog.ENTRIES:
        if not entry.needs_yes:
            assert entry.confirm is None, entry.command  # a question nothing asks would never be read
            continue
        command = " ".join([*entry.command, *entry.match.values()])
        if command not in SAYS_THE_REASONS_OWN_WORDS:
            assert entry.confirm, f"{command} needs a `confirm`, or a place in SAYS_THE_REASONS_OWN_WORDS"
            assert asked.setdefault(command, entry.confirm) == entry.confirm, command  # both `batch undo` entries ask it
        assert catalog.confirm_words(entry) == entry.confirm, command
    assert asked == QUESTIONS


def test_every_needs_yes_command_names_a_line_that_parses_back():
    """The `next` of a `needs_yes` refusal is the typed line plus `--yes`: for every built `needs_yes` command, the line
    its example gives must come back as that same command with `--yes` on (a line the person can paste and run)."""
    import shlex

    from discjockey.cli import call, parser
    checked = 0
    for entry in catalog.ENTRIES:
        if entry.planned or not entry.needs_yes or not entry.example:
            continue
        argv = [w for w in shlex.split(entry.example) if w not in ("--yes", "--dry-run")]
        env = call.yes_next(argv, {"outcome": "refused", "reason": "needs_yes", "next": []})
        if any(w in call.YES_STDIN or w.endswith("=-") for w in argv):
            assert env["next"] == [], entry.command  # a line that reads stdin names no next
            continue
        assert len(env["next"]) == 1, entry.command
        parsed = parser.parse(shlex.split(env["next"][0]["run"]))
        assert parsed.flags.yes and " ".join(parsed.command) == " ".join(entry.command), entry.command
        checked += 1
    assert checked >= 10


CONTRACT_TS = Path(__file__).resolve().parents[1] / "hub-ui" / "src" / "lib" / "bridge" / "contract.ts"


def _ts_names(text, name):  # the quoted names of `export const <name> = [ … ] as const`, comments dropped
    body = re.search(rf"export const {name} = \[(.*?)\] as const", text, re.S)
    assert body, f"{name} is not in contract.ts"
    return re.findall(r"'(\w+)'", re.sub(r"//[^\n]*", "", body.group(1)))


def test_write_methods_are_the_catalogues_writes_in_contract_order():
    # the logic checker's `flows` rule counts the calls of WRITE_METHODS (hub-ui/scripts/logic/flows.mjs)
    text = CONTRACT_TS.read_text()
    contract = _ts_names(text, "CONTRACT_METHODS")
    kinds = {m: {e.kind for e in catalog.ENTRIES if e.method == m} for m in contract}
    assert all(len(k) == 1 for k in kinds.values()), kinds
    assert _ts_names(text, "WRITE_METHODS") == [m for m in contract if kinds[m] & set(WRITES)]


def test_window_only_methods_are_the_catalogues_w_kind_in_contract_order():
    # a shot's `reads` leave them out (hub-ui/scripts/logic/reads.mjs): they are neither a read nor a write
    text = CONTRACT_TS.read_text()
    contract = _ts_names(text, "CONTRACT_METHODS")
    kinds = {m: {e.kind for e in catalog.ENTRIES if e.method == m} for m in contract}
    assert all(len(k) == 1 for k in kinds.values()), kinds
    assert _ts_names(text, "WINDOW_ONLY_METHODS") == [m for m in contract if kinds[m] == {"W"}]

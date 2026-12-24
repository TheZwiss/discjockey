"""One way to write a song's name (issue 39 phase 6, K2): every sentence, note, log line and report line a person reads
names a song by `models.song_name` ("Artist – Title", the house dash); a file is named by `names.expected_stem`
("Artist - Title"). This reads the code and finds a place that puts an artist and a title into one string by hand."""
import ast
from collections.abc import Iterator
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "discjockey"

# A call to one of these has named the song (or made a search of it) itself: what it is given isn't written by hand
NAMERS = {"named", "song_name", "expected_stem", "buy_links"}
ARTIST = {"artist", "artists", "first_artist"}

# The places that put an artist and a title together and are no name for a person, by module and function
EXCEPTIONS = {
    "names.py:expected_stem": "the file's name, \"Artist - Title\"",
    "acquire.py:acquire": "the text searched for on Qobuz",
    "candidates.py:score": "the text a version's artist is looked for in",
    "candidates.py:search_qobuz": "the text searched for",
    "fallback.py:queries": "the text searched for on YouTube and SoundCloud",
    "matching.py:fallback_match": "the text a result's artist is looked for in",
    "report.py:buy_links": "the text searched for in the shops",
    "hub/views.py:buy_links": "the text searched for in the shops",
    "hub/views.py:matches_search": "the text a typed search is looked for in",
    "hub/api.py:find_tracks": "the text a typed search is looked for in",
}


def _parts(node: ast.AST) -> Iterator[ast.AST]:
    """`node` and what it is made of, without what is handed to a namer."""
    yield node
    if isinstance(node, ast.Call):
        func = node.func
        if (func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)) in NAMERS:
            return
    for child in ast.iter_child_nodes(node):
        yield from _parts(child)


def _operands(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, ast.BinOp):
        yield from _operands(node.left)
        yield from _operands(node.right)
    else:
        yield node


def _text(node: ast.AST) -> bool:
    return isinstance(node, ast.JoinedStr) or isinstance(node, ast.Constant) and isinstance(node.value, str)


def _by_hand(node: ast.AST) -> bool:
    """Whether `node` builds one string of an artist and a title: an f-string, `join`, `format`, a `+` or `%` with a
    string in it, or a template that has a place for both."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and "{artist" in node.value and "{title" in node.value
    builds = (isinstance(node, ast.JoinedStr)
              or isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("join", "format")
              or isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)) and any(map(_text, _operands(node))))
    if not builds:
        return False
    read = {getattr(n, "id", None) or getattr(n, "attr", None) or (n.value if isinstance(n, ast.Constant) else None)
            for n in _parts(node) if isinstance(n, (ast.Name, ast.Attribute, ast.Constant))}
    return bool(read & ARTIST) and "title" in read


def _places(tree: ast.AST, inside: str = "") -> Iterator[tuple[str, int]]:
    """Each string built by hand: the function it is in and its line."""
    for node in ast.iter_child_nodes(tree):
        name = node.name if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else inside
        if _by_hand(node):
            yield name, node.lineno
        else:
            yield from _places(node, name)


def test_a_person_reads_a_song_named_one_way():
    found: dict[str, list[int]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        for function, line in _places(ast.parse(path.read_text(encoding="utf-8"))):
            found.setdefault(f"{path.relative_to(PACKAGE).as_posix()}:{function}", []).append(line)
    by_hand = {where: lines for where, lines in found.items() if where not in EXCEPTIONS}
    assert not by_hand, f"name the song with models.song_name (a file with names.expected_stem): {by_hand}"
    assert not EXCEPTIONS.keys() - found.keys(), "an exception that no place needs any more"


def test_the_check_finds_a_name_written_by_hand():
    for line in ('f"{e[\'artist\']} - {e[\'title\']}: {err}"', 'f"{\', \'.join(t.artists)} – {t.title}"',
                 '" - ".join(part for part in (artist, title) if part)', 'e.get("artist") + " - " + e.get("title")',
                 '"%s - %s" % (t.first_artist, t.title)', '"{artist} - {title}"'):
        assert list(_places(ast.parse(line))), line
    for line in ('f"{song_name(e)}: {err}"', 'f"{folder}/{expected_stem(e[\'artist\'], e[\'title\'])}.wav"',
                 '{"artist": e["artist"], "title": e["title"]}', '0.5 * title + 0.25 * artist'):
        assert not list(_places(ast.parse(line))), line

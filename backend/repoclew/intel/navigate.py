"""What a name on one line stands for inside its function, and which places in a file really use a name."""

from __future__ import annotations

import re
import time

from tree_sitter import Node

from . import components
from .explain import COMMENT, first_line, fld, last_line
from .flow import FUNCTIONS, IDENT, LAMBDA, SUPPORTED, Event, Function, Variables, _body, squash
from .parsing import parse_tree, text

MAX_OUTWARDS = 8  # functions around functions that are looked at
MAX_PLACES = 20  # in one file
_WORD = rb"[\w$\x80-\xff]"
_JOINED = re.compile(rb"(?:(?<!\.)\.|\?\.|->|::)\s*$")
_VALUE = re.compile(rb"[\w$@\x80-\xff]+(?:(?:\.|\?\.|->|::)[\w$@\x80-\xff]+)*(?:\.|\?\.|->|::)$")
_QUOTED = re.compile(r"string|heredoc|char_literal|character_literal|jsx_text|regex|^text$|raw_text")


def _places(source: bytes, name: str) -> list[int]:
    """Where a name stands as a whole word, in bytes."""
    return [m.start() for m in re.finditer(rb"(?<!%b)%b(?!%b)" % (_WORD, re.escape(name.encode()), _WORD), source)]


def _in_code(root: Node, at: int, size: int) -> Node | None:
    """The node of a name, or None when it stands in a comment or in the text of a string.

    A name inside ``f"{total}"`` is a node of its own, so it counts as code.
    """
    n = root.descendant_for_byte_range(at, at + size)
    leaf = n
    named = n is not None and (n.type in IDENT or "identifier" in n.type or n.type in ("name", "constant", "word"))
    while n is not None:
        if n.type in COMMENT or n.type.endswith("comment") or not named and _QUOTED.search(n.type):
            return None
        n = n.parent
    return leaf


def _around(n: Node) -> list[Node]:
    """The functions around a node, innermost first. The name of a function belongs to the scope outside it."""
    out, below, p = [], n, n.parent
    while p is not None and len(out) < MAX_OUTWARDS:
        if p.type in FUNCTIONS and _body(p) is not None and fld(p, "name") != below:
            out.append(p)
        below, p = p, p.parent
    return out


def _before(line: bytes, at: int) -> str:
    """What a member is taken from, as written: ``self.cart.`` for the name in ``self.cart.total()``. Empty for a name of its own."""
    if not _JOINED.search(line[:at]):
        return ""
    m = _VALUE.search(line[max(0, at - 200):at])
    return m[0].decode("utf-8", "replace") if m else "?"


def _what(e: Event | None) -> str:
    if e is None:
        return "variable"
    if e.kind in ("parameter", "import"):
        return e.kind
    p = e.node.parent if e.node is not None else None
    return "function" if p is not None and p.type in FUNCTIONS - LAMBDA and fld(p, "name") == e.node else "variable"


def _read(language: str, fn: Node, known: dict) -> tuple[Variables, list[Event]] | None:
    """The variables of a function. ``known`` keeps them while other names in the same file are looked at."""
    if fn.id not in known:
        found = Variables(language, Function(fn, "", first_line(fn), last_line(fn), _body(fn)))
        try:
            known[fn.id] = found, found.collect()
        except RecursionError:
            known[fn.id] = None
    return known[fn.id]


def _local(language: str, n: Node, lines: list[str], known: dict) -> dict | None:
    """The definition of a parameter or local variable, in the closest function that has one."""
    for fn in _around(n):
        if (got := _read(language, fn, known)) is None:
            return None
        found, events = got
        written = text(n)
        if written in found.free:
            return None  # "global total": it is not a variable of this function
        own = next((e for e in events if e.at == n.start_byte and e.action != "use"), None)
        key = own.key if own is not None else found.resolve(written, n.start_byte)
        if "#" not in key:
            continue
        first = min((e for e in events if e.key == key and e.action == "define"), key=lambda e: (e.kind != "parameter", e.at), default=None)
        line = first.line if first is not None else source_line(fn, int(key.rsplit("#", 1)[1]))
        return {"kind": _what(first), "line": line, "text": squash(lines[line - 1], 160) if 0 < line <= len(lines) else "",
                "function": {"name": text(fld(fn, "name")), "start": first_line(fn), "end": last_line(fn)}}
    return None


def source_line(fn: Node, at: int) -> int:
    """The line of a position inside a function."""
    n = fn.descendant_for_byte_range(at, at)
    return first_line(n) if n is not None else first_line(fn)


def name_at(language: str, source: bytes, line: int, name: str, column: int = 0) -> dict:
    """What a name on a line is, as far as its own function settles it.

    ``places`` has one entry per occurrence outside comments and strings: ``member`` when it is taken from a value
    (``cart.total``, with ``before`` as ``cart.``), ``label`` when it is only the name of an argument or field, and ``local`` with its definition.
    With ``column`` (counted from 1) only that occurrence is returned.
    """
    tree = parse_tree(language, source) if language in SUPPORTED else None
    if tree is None:
        return {"known": False, "places": []}
    lines = source.decode("utf-8", "replace").splitlines()
    raw = source.split(b"\n")
    if not 0 < line <= len(raw):
        return {"known": True, "places": []}
    known: dict = {}
    start, here, out = sum(len(x) + 1 for x in raw[:line - 1]), raw[line - 1], []
    bare = name.lstrip("$@")
    for at in _places(here.replace(b"$", b" ").replace(b"@", b" ") if bare != name or language in ("php", "ruby") else here, bare):
        col = len(here[:at].decode("utf-8", "replace")) + 1
        if column and not col <= column <= col + len(bare):
            continue
        n = _in_code(tree.root_node, start + at, len(bare.encode()))
        if n is None:
            continue
        if n.type not in IDENT and n.parent is not None and n.parent.type in IDENT:
            n = n.parent  # $total: the sign and the word are two nodes
        member = bool(_JOINED.search(here[:at]))
        label = not member and Variables(language, Function(n, "", line, line, None)).is_label(n)
        local = None if member or label else _local(language, n, lines, known)
        out.append({"column": col, "member": member, "before": _before(here, at), "label": label, "local": local})
    return {"known": True, "places": out[:MAX_PLACES]}


def uses_of_name(items: list[tuple[str, bytes]], name: str, seconds: float) -> list[list[dict] | None]:
    """Lines of each file that contain a name in code: not in a comment or a string, and not a local variable of that name.

    None where time ran out or nothing can be parsed.
    """
    stop, size, out = time.monotonic() + seconds, len(name.encode()), []
    for language, source in items:
        tree = parse_tree(language, source) if time.monotonic() < stop and language not in components.LANGUAGES else None  # a template uses names too
        if tree is None:
            out.append(None)
            continue
        found: dict[int, dict] = {}
        known: dict = {}
        lines = source.decode("utf-8", "replace").splitlines()
        line, since = 1, 0
        for at in _places(source, name):
            line, since = line + source.count(b"\n", since, at), at
            n = _in_code(tree.root_node, at, size)
            if n is None or line in found:
                continue
            begin = source.rfind(b"\n", 0, at) + 1
            before = _before(source[begin:at], at - begin)
            if not before and language in SUPPORTED and time.monotonic() < stop:
                local = _local(language, n, lines, known)
                if local and local["kind"] in ("parameter", "variable"):
                    continue
            found[line] = {"line": line, "column": len(source[begin:at].decode("utf-8", "replace")) + 1, "before": before}
        out.append(list(found.values()))
    return out


__all__ = ["name_at", "uses_of_name"]

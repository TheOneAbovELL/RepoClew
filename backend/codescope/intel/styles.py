"""SCSS, indented Sass and Less: variables, mixins, functions, placeholders and where they are used.

The grammar for SCSS stumbles over common spellings (``@use "a" as b``, ``!default``), so names are read from the text
here, statement by statement. A name is only linked to a definition that the file can see through its imports.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from typing import TYPE_CHECKING

from .model import Edge, ImportRef, ParsedFile, Symbol

if TYPE_CHECKING:
    from .linking import Linker

MAX_STATEMENT, MAX_NAMES, MAX_DEPTH, MAX_REACH = 4_000, 20_000, 4, 400
_NOT_NEWLINE = re.compile(r"[^\r\n]")
_COMMENT = re.compile(r"/\*|//|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|url\([^)\n]*\)")
_CUT = re.compile(r"#\{|[{};]|\([^(){}\"']*\)|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|url\([^)\n]*\)")
_DEFINES = re.compile(r"\s*@(mixin|function)\s+([\w-]+)\s*(?:\((.*)\))?\s*$", re.S)
_VARIABLE = re.compile(r"\s*(\$[\w-]+|@(?!media\b|supports\b|import\b|charset\b|font-face\b|keyframes\b|plugin\b|namespace\b|layer\b|page\b|container\b|property\b|detach)[\w-]+)\s*:(?!:)\s*(.*)$", re.S)
_LESS_MIXIN = re.compile(r"\s*([.#][\w-]+)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*(?:when\b.*)?$", re.S)
_LESS_CALL = re.compile(r"\s*(?:[.#][\w-]+\s*>?\s*)*?([.#][\w-]+)\s*(?:\(.*\))?\s*(?:!important)?\s*$", re.S)
_INCLUDE = re.compile(r"\s*@include\s+(?:([\w-]+)\.)?([\w-]+)")
_EXTEND = re.compile(r"\s*@extend\s+([%.][\w-]+)")
_IMPORTS = re.compile(r"\s*@(use|forward|import)\b(.*)$", re.S)
_QUOTED = re.compile(r"[\"']([^\"'\n]+)[\"']")
_AS = re.compile(r"[\"']\s+as\s+([\w-]+|\*)")
_USED = re.compile(r"(?:(?<![\w$@.-])([\w-]+)\.)?(\$[\w-]+)(?!\s*:)")
_LESS_USED = re.compile(r"(?<![\w@-])@\{?([\w-]+)\}?")
_CALLED = re.compile(r"(?<![\w$@.#%-])(?:([\w-]+)\.)?([a-zA-Z_][\w-]*)\(")
_CSS_FUNCTIONS = set("url var calc min max clamp rgb rgba hsl hsla hwb lab lch oklab oklch color color-mix linear-gradient radial-gradient conic-gradient repeating-linear-gradient "
                     "repeating-radial-gradient translate translateX translateY translateZ translate3d scale scaleX scaleY scale3d rotate rotateX rotateY rotateZ skew skewX skewY matrix matrix3d perspective "
                     "cubic-bezier steps attr counter counters env format local minmax repeat fit-content blur brightness contrast drop-shadow grayscale hue-rotate invert opacity saturate sepia "
                     "not is where has nth-child nth-last-child nth-of-type nth-last-of-type lang dir host slotted path polygon circle ellipse inset image-set and or if".split())


def candidates(folder: str, module: str) -> list[str]:
    """The files that ``@use "a/b"`` can mean, in the order in which Sass and Less look for them."""
    module = module.removeprefix("~")
    if module.startswith(("http:", "https:", "//", "sass:")):
        return []
    base = posixpath.normpath(posixpath.join(folder, module))
    head, name = posixpath.split(base)
    if name.endswith((".scss", ".sass", ".less", ".css")):
        return [base, posixpath.join(head, "_" + name)]
    out = [posixpath.join(head, mark + name + ext) for ext in (".scss", ".sass", ".less", ".css") for mark in ("", "_")]
    return out + [posixpath.join(base, mark + "index" + ext) for ext in (".scss", ".sass") for mark in ("_", "")]


def _without_comments(text: str) -> str:
    out, at = [], 0
    while m := _COMMENT.search(text, at):
        out.append(text[at: m.start()])
        at = m.end()
        if m[0] in ("/*", "//"):
            end = text.find("*/", at) + 2 if m[0] == "/*" else text.find("\n", at)
            end = len(text) if end < 2 else end
            out.append(_NOT_NEWLINE.sub(" ", text[m.start(): end]))
            at = end
        else:
            out.append(m[0])
    return "".join([*out, text[at:]])


def _braced(text: str) -> str:
    """Indented Sass written with braces, each statement on the line it had."""
    open_at = [0]
    rows = [(i, line) for i, line in enumerate(text.split("\n")) if line.strip()]
    lines = text.split("\n")
    result = [""] * len(lines)
    for n, (i, line) in enumerate(rows):
        depth = len(line) - len(line.lstrip())
        closing = 0
        while len(open_at) > 1 and depth <= open_at[-1]:
            open_at.pop()
            closing += 1
        after = rows[n + 1][1] if n + 1 < len(rows) else ""
        deeper = bool(after) and len(after) - len(after.lstrip()) > depth
        body = re.sub(r"^\s*=([\w-]+)", r"@mixin \1", line)
        body = re.sub(r"^\s*\+([\w-])", r"@include \1", body)
        if closing:
            result[rows[n - 1][0]] += "}" * closing
        result[i] = body.rstrip("\r") + (" {" if deeper else ";")
        if deeper:
            open_at.append(depth)
    if rows:
        result[rows[-1][0]] += "}" * (len(open_at) - 1)
    return "\n".join(result)


def _parameters(said: str | None) -> list[str]:
    return [p.strip()[:80] for p in re.split(r"[,;](?![^()]*\))", said or "") if p.strip()][:30]


class _Reader:
    def __init__(self, text: str, out: ParsedFile, less: bool):
        self.text, self.out, self.less = text, out, less
        self.line, self.since = 1, 0
        self.open: list[int | None] = []  # the symbol of each block around the present place
        self.local: list[set[str]] = [set()]
        self.names = 0

    def at(self, place: int) -> int:
        self.line, self.since = self.line + self.text.count("\n", self.since, place), place
        return self.line

    def owner(self) -> int | None:
        return next((i for i in reversed(self.open) if i is not None), None)

    def symbol(self, name: str, kind: str, line: int, said: str, params: list[str] | None = None) -> int:
        self.out.symbols.append(Symbol(name, kind, line, line, signature=re.sub(r"\s+", " ", said).strip()[:160], parent=self.owner(), exported=True, params=params or [], name_line=line))
        return len(self.out.symbols) - 1

    def use(self, what: str, name: str, space: str, line: int) -> None:
        if self.names < MAX_NAMES and not any(name in x for x in self.local):
            self.names += 1
            self.out.wires.append({"kind": "style", "what": what, "name": name, "space": space, "line": line, "in": self.owner()})

    def values(self, said: str, line: int) -> None:
        for m in _USED.finditer(said):
            self.use("variable", m[2], m[1] or "", line + said.count("\n", 0, m.start()))
        if self.less:
            for m in _LESS_USED.finditer(said):
                self.use("variable", "@" + m[1], "", line + said.count("\n", 0, m.start()))
        for m in _CALLED.finditer(said):
            if m[2] not in _CSS_FUNCTIONS:
                self.use("function", m[2], m[1] or "", line + said.count("\n", 0, m.start()))

    def imports(self, how: str, said: str, line: int) -> None:
        for m in _QUOTED.finditer(re.split(r"\bwith\s*\(", said)[0]):
            alias = _AS.search(said) if how == "use" else None
            space = alias[1] if alias else re.sub(r"\.\w+$", "", posixpath.basename(m[1])).lstrip("_") if how == "use" else "*"
            self.out.imports.append(ImportRef(m[1], ["*"] if space == "*" else [], {} if space == "*" else {space: "*"}, line, how))

    def statement(self, said: str, place: int, opens: bool) -> None:
        lead = len(said) - len(said.lstrip())
        line = self.at(place + lead)
        said = said[lead:]
        if not said:
            if opens:
                self.open.append(None)
                self.local.append(set())
            return
        idx: int | None = None
        inner: set[str] = set()
        if m := _DEFINES.match(said):
            params = _parameters(m[3])
            idx = self.symbol(m[2], m[1], line, said, params)
            inner = {p.split(":")[0].strip().rstrip(".") for p in params}
            self.values(" ".join(p.partition(":")[2] for p in params), line)
        elif (m := _VARIABLE.match(said)) and not (opens and not self.less):
            if not self.open:
                known = {s.name for s in self.out.symbols[-400:] if s.kind == "variable"}
                if m[1] not in known:
                    self.symbol(m[1], "variable", line, said)
            else:
                self.local[-1].add(m[1])
            self.values(m[2], line)
        elif m := _IMPORTS.match(said):
            self.imports(m[1], m[2], line)
        elif m := _INCLUDE.match(said):
            self.use("mixin", m[2], m[1] or "", line)
            self.values(said[m.end():], line)
        elif m := _EXTEND.match(said):
            self.use("selector", m[1], "", line)
        elif opens and self.less and (m := _LESS_MIXIN.match(said)):
            params = _parameters(m[2])
            idx = self.symbol(m[1], "mixin", line, said, params)
            inner = {p.split(":")[0].strip() for p in params}
        elif not opens and self.less and self.open and (m := _LESS_CALL.match(said)):
            self.use("mixin", m[1], "", line)
            self.values(said, line)
        elif opens and not said.startswith("@"):
            if len(self.open) < MAX_DEPTH and not re.fullmatch(r"(from|to|[\d.]+%)(\s*,\s*(from|to|[\d.]+%))*\s*", said):
                idx = self.symbol(re.sub(r"\s+", " ", said).strip()[:120], "selector", line, said)
            self.values(said, line)
        else:
            if m := re.match(r"@(each|for)\s+([^:{]*?)\s+(?:in|from)\b", said):
                inner = {x.strip() for x in m[2].split(",")}
            if inner and opens:
                self.local.append(inner)
                self.values(said[m.end():], line)
                self.local.pop()
            else:
                self.values(said, line)
        if opens:
            self.open.append(idx)
            self.local.append(inner)

    def run(self) -> None:
        text, start, at = self.text, 0, 0
        gaps = 0  # "#{$name}" inside a statement
        while m := _CUT.search(text, at):
            at = m.end()
            if m[0] == "#{" or self.less and m[0] == "{" and text[m.start() - 1: m.start()] == "@":
                gaps += 1
            elif m[0] == "}" and gaps:
                gaps -= 1
            elif m[0] in "{};" and len(m[0]) == 1:
                gaps = 0
                self.statement(text[start: m.start()][:MAX_STATEMENT], start, m[0] == "{")
                start = at
                if m[0] == "}" and self.open:
                    idx = self.open.pop()
                    self.local.pop()
                    if idx is not None:
                        self.out.symbols[idx].end_line = self.at(m.start())
        self.statement(text[start:][:MAX_STATEMENT], start, False)
        last = text.count("\n") + 1
        for idx in self.open:
            if idx is not None:
                self.out.symbols[idx].end_line = last


def dialect(source: str) -> str:
    """scss, sass or less. The three share one entry in the list of languages, and the parser does not see the file name."""
    if "{" not in source and re.search(r"(?m)^\s*(?:[=+][\w-]+|[$.#&%@\w][^;\n]*)\s*$", source):
        return "sass"
    if "$" not in source and re.search(r"(?m)^\s*(?:@[\w-]+\s*:|\.[\w-]+\s*\([^)\n]*\)\s*[;{]|@import\s*\()", source):
        return "less"
    return "scss"


def neutralise(source: bytes) -> bytes:
    """The spellings that the grammar does not know, replaced by spaces of the same length."""
    blank = lambda m: b" " * len(m[0])  # noqa: E731
    source = re.sub(rb"(?<=[\"'])[ \t]+as[ \t]+(?:[\w-]+|\*)", blank, source)
    source = re.sub(rb"(@include[ \t]+)([\w-]+\.)(?=[\w-])", lambda m: m[1] + b" " * len(m[2]), source)
    source = re.sub(rb"(?<=[( ])#\{(\$[\w-]+)\}", rb"  \1 ", source)
    return re.sub(rb"!(?:default|global)\b|@extend[ \t]+%[\w-]+(?:[ \t]+!optional)?[ \t]*;", blank, source)


def finish(source: bytes, out: ParsedFile) -> ParsedFile:
    text = source.decode("utf-8", "replace")
    kind = dialect(text)
    clean = _without_comments(text)
    if kind != "scss":
        out.has_errors, out.note = False, f"{'Indented Sass' if kind == 'sass' else 'Less'}: names, imports and uses are read from the text"
    _Reader(_braced(clean) if kind == "sass" else clean, out, kind == "less").run()
    return out


# ---- between files -------------------------------------------------------------------------------
_KIND = {"mixin": {"mixin"}, "function": {"function"}, "variable": {"variable"}, "selector": {"selector"}}


def link_styles(k: Linker) -> None:
    """Uses of names to their definitions, as far as imports make them visible."""
    paths = [p for p, pf in k.files.items() if pf.language == "scss"]
    if not paths:
        return
    own: dict[str, dict[tuple[str, str], int]] = {}
    named: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)
    for p in paths:
        here = own[p] = {}
        for i, s in enumerate(k.files[p].symbols):
            if s.kind in _KIND and (s.parent is None or s.kind == "mixin"):
                here.setdefault((s.kind, s.name), i)
        for key, i in here.items():
            named[key].append((p, i))
    opened: dict[str, list[tuple[str, str]]] = defaultdict(list)  # file -> (name space, file); "*" when names need none
    for p in paths:
        for imp in k.files[p].imports:
            target = next((c for c in candidates(posixpath.dirname(p), imp.module) if c in own), None) or next((c for c in _from_roots(k, imp.module) if c in own), None)
            if target:
                opened[p].append((next(iter(imp.aliases), "*"), target))

    def seen(path: str, key: tuple[str, str]) -> list[tuple[str, int]]:
        """Every definition that a file hands on: its own and those of what it imports or forwards."""
        found, todo, done = [], [path], set()
        while todo and len(done) < MAX_REACH:
            p = todo.pop(0)
            if p in done:
                continue
            done.add(p)
            if key in own[p]:
                found.append((p, own[p][key]))
                continue
            todo += [t for space, t in opened[p] if space == "*"]
        return found

    for p in paths:
        rows: dict[tuple, Edge] = {}
        for w in k.files[p].wires:
            if w["kind"] != "style":
                continue
            key = (w["what"], w["name"])
            if w["space"]:
                found = [x for space, t in opened[p] if space == w["space"] for x in seen(t, key)]
                conf, how = 1.0, f"loaded as {w['space']}"
            else:
                found = seen(p, key)
                conf, how = 1.0, "same file" if found and found[0][0] == p else "import"
            found = list(dict.fromkeys(found))
            if len(found) > 1:
                conf, how = 0.7, "first of several imported definitions"
            elif not found and not w["space"] and w["what"] != "selector" and len(alone := named.get(key, ())) == 1:
                found, conf, how = list(alone), 0.7, "only definition with this name"  # the file that imports both puts them together
            if not found:
                continue
            target, src = found[0], (p, w["in"]) if w["in"] is not None else None
            if src == target:
                continue
            kind = "calls" if w["what"] in ("mixin", "function") else "references"
            row = (kind, src, target)
            if row not in rows or rows[row].confidence < conf:
                rows[row] = Edge(kind, p, target[0], src, target, w["line"], conf, how, "extends" if w["what"] == "selector" else "")
        k.out.edges += rows.values()


def _from_roots(k: Linker, module: str) -> list[str]:
    """``@import "wildcard/src/breakpoints"``: from the root of the repository, or from a folder that build tools add."""
    module = module.removeprefix("~")
    if module.startswith("."):
        return []
    out = candidates("", module)
    for name, folder in k.workspaces.items():
        if module.startswith(name + "/"):
            out += candidates(folder, module[len(name) + 1:])
    for folder in ("src", "src/styles", "styles", "scss", "client", "assets", "app/assets/stylesheets", "_sass", "packages"):
        out += candidates(folder, module)
    return out

"""Vue and Svelte files: one file with a script, a template and styles.

The script is read with the grammar of its own language. Everything around it is replaced by spaces, so every byte
offset and line number stays valid. The template is scanned here for the components it shows and the functions it calls.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass

from .model import CallRef, ImportRef, ParsedFile, Symbol

LANGUAGES = ("vue", "svelte", "astro")
_FENCE = re.compile(rb"\A\s*---[ \t]*\r?\n(.*?)^---[ \t]*$", re.S | re.M)  # the script of an Astro file stands before the template
UNNAMED = "component"  # what a component is called until the name of its file is known
MAX_BLOCKS, MAX_TAG, MAX_EXPRESSION, MAX_USES, MAX_OPEN = 24, 20_000, 4_000, 4_000, 40

_NOT_NEWLINE = re.compile(rb"[^\r\n]")
_BLOCK = re.compile(rb"<!--|<(script|style)(?=[\s>])", re.I)
_QUOTED = re.compile(r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\"""")
_TAG = re.compile(r"<([A-Za-z][\w.:-]*)")
_SPACE = re.compile(r"\s*/?\s*")
_ATTRIBUTE = re.compile(r"[^\s=>/{\"']+")
_EQUALS = re.compile(r"\s*=\s*")
_BARE = re.compile(r"[^\s>\"'{]+")
_MARK = re.compile(r"[{}\"'`]|\\.", re.S)
_CALL = re.compile(r"(?<![\w$.?])((?:[A-Za-z_$][\w$]*(?:\?\.|\.))*)([A-Za-z_$][\w$]*)\s*\(")
_PLAIN = re.compile(r"^\s*((?:[A-Za-z_$][\w$]*\.)*)([A-Za-z_$][\w$]*)\s*$")
_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_ARROW = re.compile(r"(?:\(([^()]{0,300})\)|(?<![\w$.])([A-Za-z_$][\w$]*))\s*=>")
_NO_CALL = {"if", "for", "while", "switch", "return", "function", "catch", "typeof", "await", "new", "in", "of", "async"}
_FOR = re.compile(r"^\s*\(?([^()]{0,300}?)\)?\s+(?:in|of)\s+(.*)$", re.S)
_EACH = re.compile(r"^#each\s+(.*?)\s+as\s+([^()]{0,300}?)(?:\s*\((.*)\))?\s*$", re.S)
_BLOCK_WORD = re.compile(r"^(?:#if|:else\s+if|#key|#await|@html|@render|@attach|@debug|:then|:catch|#snippet|@const|/\w+|:else)\b")


@dataclass(slots=True)
class Block:
    kind: str  # script | style
    attributes: str
    start: int  # of the contents
    end: int


def blocks(source: bytes) -> list[Block]:
    """The scripts and styles of the file. A tag inside a comment is not one."""
    out: list[Block] = []
    at = 0
    if m := _FENCE.match(source):
        out.append(Block("script", ' lang="ts" fence', m.start(1), m.end(1)))
        at = m.end()
    while len(out) < MAX_BLOCKS and (m := _BLOCK.search(source, at)):
        if not m[1]:
            at = source.find(b"-->", m.end())
            if at < 0:
                break
            continue
        kind = m[1].lower()
        head = _tag_end(source[m.end(): m.end() + MAX_TAG].decode("latin-1"))
        if head < 0:
            break
        start = m.end() + head
        if source[start - 2: start - 1] == b"/":  # <script src="./pet.ts" />
            out.append(Block(kind.decode(), source[m.end(): start - 2].decode("utf-8", "replace"), start, start))
            at = start
            continue
        close = re.compile(rb"</" + kind + rb"\s*>", re.I).search(source, start)
        end = close.start() if close else len(source)
        out.append(Block(kind.decode(), source[m.end(): start - 1].decode("utf-8", "replace"), start, end))
        at = close.end() if close else len(source)
    return out


def _tag_end(text: str) -> int:
    """Where a tag ends, past a ">" that stands inside quotes."""
    quote = ""
    for i, c in enumerate(text):
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'":
            quote = c
        elif c == ">":
            return i + 1
    return -1


def _said(attributes: str, name: str) -> str:
    m = re.search(rf"(?<![\w-]){name}\s*=\s*[\"']?([^\"'\s>]+)", attributes)
    return m[1] if m else ""


def _only(source: bytes, parts: list[Block]) -> bytes:
    """The file with nothing left but these parts, each where it was."""
    out, at = [], 0
    for b in parts:
        out += [_NOT_NEWLINE.sub(b" ", source[at: b.start]), source[b.start: b.end]]
        at = b.end
    return b"".join([*out, _NOT_NEWLINE.sub(b" ", source[at:])])


def _script_language(scripts: list[Block]) -> str:
    said = {_said(b.attributes, "lang").lower() for b in scripts}
    return "tsx" if said & {"tsx"} else "typescript" if said & {"ts", "typescript"} else "jsx" if said & {"jsx"} else "javascript"


def unwrap(language: str | None, source: bytes) -> tuple[str | None, bytes]:
    """The language and the text to analyse code with. Other languages come back as they are."""
    if language not in LANGUAGES:
        return language, source
    scripts = [b for b in blocks(source) if b.kind == "script"]
    return _script_language(scripts), _only(source, scripts)


def markup(source: bytes) -> bytes:
    """The template: the file without scripts, styles and comments."""
    out = bytearray(source)
    for b in blocks(source):
        out[b.start: b.end] = _NOT_NEWLINE.sub(b" ", source[b.start: b.end])
    at = 0
    while (start := out.find(b"<!--", at)) >= 0:
        end = out.find(b"-->", start)
        end = len(out) if end < 0 else end + 3
        out[start:end] = _NOT_NEWLINE.sub(b" ", bytes(out[start:end]))
        at = end
    return bytes(out)


def parts(language: str, source: bytes, start: int, end: int) -> list[tuple[str, bytes, int, int]]:
    """How to read some lines: (language, text, first line, last line) for each part of the file they touch."""
    found: list[tuple[str, bytes, int, int]] = []
    line = lambda at: source.count(b"\n", 0, at) + 1  # noqa: E731
    known = blocks(source)
    scripts = [b for b in known if b.kind == "script"]
    page, at = markup(source), start
    for b in known:
        first, last = line(b.start) + (source[b.start: b.start + 2].lstrip(b"\r")[:1] == b"\n"), line(max(b.start, len(source[: b.end].rstrip())))
        if last < at or first > end or first > last or not source[b.start: b.end].strip():
            continue
        if first > at:
            found.append(("html", page, at, first - 1))
        style = "css" if _said(b.attributes, "lang").lower() in ("", "css", "postcss") else "scss"
        found.append((_script_language(scripts), _only(source, scripts), max(first, at), min(last, end)) if b.kind == "script" else (style, _only(source, [b]), max(first, at), min(last, end)))
        at = last + 1
    if at <= end:
        found.append(("html", page, at, end))
    lines = source.split(b"\n")
    return [f for f in found if any(x.strip() for x in lines[f[2] - 1: f[3]])] or found[:1]


# ---- the template --------------------------------------------------------------------------------
def _balanced(text: str, at: int) -> int:
    """Where the brace at ``at`` is closed, -1 when it is not within reach."""
    depth, limit = 0, min(len(text), at + MAX_EXPRESSION)
    while m := _MARK.search(text, at, limit):
        at, c = m.end(), m[0]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if not depth:
                return at
        elif c in "\"'`":
            while (m := re.compile(r"\\.|" + re.escape(c), re.S).search(text, at, limit)) and m[0] != c:
                at = m.end()
            if not m:
                return -1
            at = m.end()
    return -1


def _attributes(text: str, at: int, unclosed: list[int]) -> tuple[list[tuple[str, str, int]], int]:
    """(name, value, where the value starts) of each attribute, and where the tag ends. The value of ``{...x}`` has no name."""
    out: list[tuple[str, str, int]] = []
    stop = min(len(text), at + MAX_TAG)
    while at < stop:
        at = _SPACE.match(text, at).end()
        if at >= stop or text[at] == ">":
            return out, at + 1
        if text[at] == "{":
            end = _balanced(text, at)
            if end < 0:
                unclosed.append(at)
                return out, at + 1
            out.append(("", text[at + 1: end - 1], at + 1))
            at = end
            continue
        m = _ATTRIBUTE.match(text, at)
        if not m:
            at += 1
            continue
        at = m.end()
        if not (eq := _EQUALS.match(text, at)):
            out.append((m[0], "", at))
            continue
        at = eq.end()
        c = text[at: at + 1]
        if c in ("\"", "'") and c:
            end = text.find(c, at + 1, stop)
            if end < 0:
                return out, at + 1
            out.append((m[0], text[at + 1: end], at + 1))
            at = end + 1
        elif c == "{":
            end = _balanced(text, at)
            if end < 0:
                unclosed.append(at)
                return out, at + 1
            out.append((m[0], "{" + text[at + 1: end - 1] + "}", at))
            at = end
        elif b := _BARE.match(text, at):
            out.append((m[0], b[0], at))
            at = b.end()
    return out, at


@dataclass(slots=True)
class Template:
    """What a template uses. ``bound`` are names that it defines itself, such as the variable of a loop."""

    shown: list[tuple[str, int]]
    expressions: list[tuple[str, int, bool]]  # text, where it starts, whether a function's name alone means that it is called
    bound: set[str]


def _bind(t: Template, pattern: str) -> None:
    t.bound.update(_NAME.findall(re.sub(r"[\w$]+\s*:", "", pattern)))


def _vue_attribute(t: Template, name: str, value: str, at: int) -> None:
    if name.startswith(("v-slot", "#")):
        _bind(t, value)
    elif name == "v-for":
        if m := _FOR.match(value):
            _bind(t, m[1])
            t.expressions.append((m[2], at + m.start(2), False))
    elif name.startswith(("@", "v-on:")):
        t.expressions.append((value, at, True))
    elif name.startswith((":", "v-")):
        t.expressions.append((value, at, False))


def _svelte_expression(t: Template, said: str, at: int, handler: bool) -> None:
    if m := _EACH.match(said):
        _bind(t, m[2])
        t.expressions.append((m[1], at + m.start(1), False))
        return
    if said.startswith(("#snippet", ":then", ":catch", "@const")):
        head, sep, rest = said.partition("=")
        if said.startswith("@const"):
            _bind(t, head[6:])
            t.expressions.append((rest, at + len(head) + len(sep), False))
        else:
            _bind(t, said.split(None, 1)[1] if " " in said else "")
        return
    if said.startswith("#await") and (m := re.search(r"\s(?:then|catch)\s+([\w$]+)\s*$", said)):
        t.bound.add(m[1])
        said = said[: m.start()]
    word = _BLOCK_WORD.match(said)
    skip = word.end() if word else 0
    t.expressions.append((said[skip:], at + skip, handler))


def _read(language: str, text: str) -> Template:
    t = Template([], [], set())
    at, unclosed = 0, []  # braces without an end: looking for it again and again would take minutes in a file made for that
    opening = re.compile(r"<[A-Za-z]|\{\{" if language == "vue" else r"<[A-Za-z]|\{")
    while len(t.shown) + len(t.expressions) < MAX_USES and len(unclosed) < MAX_OPEN and (m := opening.search(text, at)):
        if m[0].startswith("<"):
            tag = _TAG.match(text, m.start())
            t.shown.append((tag[1], m.start()))
            given, at = _attributes(text, tag.end(), unclosed)
            for name, value, where in given:
                if language == "vue":
                    _vue_attribute(t, name, value, where)
                elif not name:
                    _svelte_expression(t, value, where, False)
                elif value.startswith("{"):
                    _svelte_expression(t, value[1:-1], where + 1, name.startswith("on") or name.startswith("use:"))
                elif "{" in value:
                    for x in re.finditer(r"\{([^{}]{1,500})\}", value):
                        _svelte_expression(t, x[1], where + x.start(1), False)
                if language == "svelte" and name.startswith("use:"):
                    t.expressions.append((name[4:], where, True))
        elif language == "vue":
            end = text.find("}}", m.end(), m.end() + MAX_EXPRESSION)
            if end > 0:
                t.expressions.append((text[m.end(): end], m.end(), False))
            at = end + 2 if end > 0 else m.end()
        else:
            end = _balanced(text, m.start())
            if end > 0:
                _svelte_expression(t, text[m.end(): end - 1], m.end(), False)
            else:
                unclosed.append(m.start())
            at = end if end > 0 else m.end()
    return t


def _in_expression(said: str, handler: bool) -> Iterator[tuple[str, str, int, str]]:
    """(receiver, name, place, kind) of what an expression calls or, for a handler, names."""
    said = _QUOTED.sub(lambda m: "\"" + " " * (len(m[0]) - 2) + "\"", said[:MAX_EXPRESSION])
    if handler and (m := _PLAIN.match(said)):
        yield m[1].rstrip("."), m[2], m.start(2), "event"
        return
    for m in _CALL.finditer(said):
        if m[2] not in _NO_CALL:
            yield m[1].replace("?.", ".").rstrip("."), m[2], m.start(2), "call"


def _uses(language: str, source: bytes) -> list[tuple[str, str, int, str]]:
    """(receiver, name, line, kind) for everything the template shows or calls."""
    text = markup(source).decode("utf-8", "replace")
    t = _read(language, text)
    for said, _, _ in t.expressions:
        for m in _ARROW.finditer(said):
            _bind(t, m[1] or m[2] or "")
    found: list[tuple[str, str, int, str]] = []
    if language == "astro":  # {posts.map((post) => <Card post={post} />)}: elements also stand inside expressions
        t.shown = [(m[1], m.start()) for m in re.finditer(r"<([A-Za-z][\w.]*)(?=[\s/>])", text)][:MAX_USES]
    for tag, at in t.shown:
        head, _, name = tag.rpartition(".")
        if head and head.split(".")[0] not in t.bound:
            found.append((head, name, at, "render"))
        elif not head and tag[0].isupper() and tag not in t.bound:
            found.append(("", tag, at, "render"))
        elif language == "vue" and "-" in tag and ":" not in tag:
            found.append(("", "".join(x[:1].upper() + x[1:] for x in tag.split("-")), at, "render"))
    for said, at, handler in t.expressions:
        for receiver, name, place, kind in _in_expression(said, handler):
            if (receiver.split(".")[0] or name) not in t.bound:
                found.append((receiver, name, at + place, kind))
    out, line, since = [], 1, 0
    for receiver, name, at, kind in sorted(found, key=lambda x: x[2]):
        line, since = line + text.count("\n", since, at), at
        out.append((receiver, name, line, kind))
    return out


# ---- the whole file ------------------------------------------------------------------------------
def finish(language: str, source: bytes, out: ParsedFile) -> ParsedFile:
    """Add the component itself and what its template uses to what was found in the script."""
    found = blocks(source)
    lines = max(1, source.count(b"\n") + (not source.endswith(b"\n")))
    own = {s.name for s in out.symbols if s.parent is None and s.kind != "method"}
    me = len(out.symbols)
    out.symbols.append(Symbol(UNNAMED, "function", 1, lines, signature=f"<{UNNAMED}>", exported=True, name_line=1, meta={"component": language.capitalize()}))
    out.default_export, out.flags = UNNAMED, [*out.flags, "component"]
    every_time = [b for b in found if b.kind == "script" and (language == "vue" and re.search(r"(?<![\w-])setup\b", b.attributes) or language == "svelte" and not re.search(r"\bmodule\b", b.attributes) or b.attributes.endswith("fence"))]
    ranges = [(source.count(b"\n", 0, b.start) + 1, source.count(b"\n", 0, b.end) + 1) for b in every_time]
    calls = out.calls
    for c in calls:  # this part of the script runs for every component that is shown
        if c.caller is None and any(a <= c.line <= b for a, b in ranges):
            c.caller = me
    options = [s for s in out.symbols if s.kind == "method" and s.parent is None] if language == "vue" else []
    if options:  # export default { methods: { save() {} } }: the parts of the object are the members of the component
        out.symbols[me].kind = "class"
        for s in options:
            s.parent = me
            s.meta.pop("owner", None)
    members = {s.name for s in options}
    for receiver, name, line, kind in _uses(language, source):
        if kind != "render" and not receiver and name not in own and name in members:
            receiver, kind = "this", "call"  # the options of a Vue component: methods, computed
        calls.append(CallRef(name, line, receiver, me, kind, via="." if receiver else ""))
    out.calls = calls
    for b in found:
        if src := _said(b.attributes, "src"):
            out.imports.append(ImportRef(src, [], {}, source.count(b"\n", 0, b.start) + 1, "asset"))
    return out


def page(path: str, bases: Collection[str]) -> tuple[str, str] | None:
    """(framework, address) of a component that a framework shows because of its place in the folders."""
    if m := re.search(r"(?:^|/)routes/((?:[^/]+/)*)\+page(?:@[^/]*)?\.svelte$", path):  # nothing but SvelteKit names a file so
        return "SvelteKit page", "/".join(re.sub(r"\[(\w+)=\w+\]", r"[\1]", x) for x in m[1].split("/") if x and not re.fullmatch(r"\(.*\)", x))
    if (m := re.search(r"(?:^|/)pages/(.*)\.vue$", path)) and any(f"nuxt.config{x}" in bases for x in (".ts", ".js", ".mjs")):
        return "Nuxt page", re.sub(r"(^|/)index$", "", m[1])
    return None


def answers(path: str) -> str | None:
    """The address that a SvelteKit ``+server`` file answers."""
    m = re.search(r"(?:^|/)routes/((?:[^/]+/)*)\+server\.[jt]s$", path)
    return "/".join(x for x in m[1].split("/") if x and not re.fullmatch(r"\(.*\)", x)) if m else None


def name_from(path: str) -> str:
    """The name that others import a component by: that of its file, with that of its folder for an index and for a SvelteKit page."""
    folder, base = posixpath.split(path)
    stem = base.rsplit(".", 1)[0]
    if folder and (stem.lower() == "index" or stem.startswith("+")):
        stem = posixpath.basename(folder) + ("" if stem[0] != "+" else f" {stem}")
    words = re.findall(r"[A-Za-z0-9]+", stem)
    said = "".join(w[:1].upper() + w[1:] for w in words)
    return said if said and not said[0].isdigit() else f"Component{said}"


def named(path: str, pf: ParsedFile) -> None:
    """Give a component its name. The parser does not know the path, because equal files are parsed once."""
    if "component" not in pf.flags or pf.default_export != UNNAMED:
        return
    s = next((s for s in reversed(pf.symbols) if s.name == UNNAMED and "component" in s.meta), None)
    if s is not None:
        taken = {x.name for x in pf.symbols if x.parent is None}
        name = name_from(path)
        s.name = pf.default_export = name if name not in taken else f"{name}Component"
        s.signature = f"<{s.name}>"

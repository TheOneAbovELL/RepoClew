"""What a class consists of: its fields with their types, which members belong to the class itself, and its type parameters.

``describe`` fills ``Symbol.meta`` while a file is parsed, so that nobody has to read the source again:

- ``attrs``: fields as ``{"name", "type", "line"}`` with ``access`` (private, protected, internal), ``static``, ``const``
  and ``set_in`` (``constructor`` when only the constructor names it, ``parameters`` when the head of the class declares it).
- ``generics``: names of type parameters.
- ``variants``: for a Rust enum, what each variant holds.
- on methods: ``member`` (static, class, property) and ``access``, when they are not the usual case.
"""

from __future__ import annotations

import re

from .model import FUNCTION_KINDS, TYPE_KINDS, ParsedFile

MAX_FIELDS, MAX_LINES = 60, 1500
_WORDS = r"(?:(?:public|private|protected|internal|static|final|readonly|const|volatile|transient|override|virtual|required|abstract|sealed|new|declare|open|lateinit|mutable|inline|constexpr|late|var|fileprivate|weak|lazy|accessor)\s+)*"
_TYPE = r"[\w.:$\\]+(?:\s*<[^;=(){}]*>)?(?:\[[\],\d]*\])*[?*&]*"
_FIELD = {
    "java": rf"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?P<w>{_WORDS})(?P<t>{_TYPE})\s+(?P<n>\w+)\s*(?:=(?!=)|;)",
    "csharp": rf"^\s*(?:\[[^\]]*\]\s*)*(?P<w>{_WORDS})(?P<t>{_TYPE})\s+(?P<n>\w+)\s*(?:=(?!=)|;)",
    "cpp": rf"^\s*(?P<w>{_WORDS})(?P<t>(?:const\s+|unsigned\s+|struct\s+)*{_TYPE})\s+[*&]*(?P<n>\w+)\s*(?:\[[^\]]*\]\s*)?(?:[A-Z][A-Z0-9_]{{3,}}\s*\([^()]*\)\s*)?(?:=(?!=)[^;]*|\{{[^;]*\}})?;",
    "dart": rf"^\s*(?P<w>{_WORDS})(?P<t>{_TYPE})\s+(?P<n>\w+)\s*(?:=(?!=)|;)",
    "kotlin": rf"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?P<w>{_WORDS})(?:val|var)\s+(?P<n>\w+)\s*(?::\s*(?P<t>[^=\n{{]+?))?\s*(?:=|$|by\b|get\()",
    "swift": rf"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?P<w>{_WORDS})(?:let|var)\s+(?P<n>\w+)\s*(?::\s*(?P<t>[^=\n{{]+?))?\s*(?:=|$|\{{)",
    "scala": rf"^\s*(?P<w>{_WORDS})(?:val|var)\s+(?P<n>\w+)\s*(?::\s*(?P<t>[^=\n{{]+?))?\s*(?:=|$)",
    "typescript": rf"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?P<w>{_WORDS})(?P<n>#?[\w$]+)[?!]?\s*(?::\s*(?P<t>[^=;]+?))?\s*(?:=(?![=>])|;|,?$)",
    "php": r"^\s*(?P<w>(?:(?:public|private|protected|static|readonly|var)\s+)+)(?P<t>\??[\w\\|]+\s+)?\$(?P<n>\w+)\s*(?:=|;)",
    "go": r"^\s+(?P<n>\w+(?:\s*,\s*\w+)*)\s+(?P<t>[^\s`/][^`/]*?)\s*(?:`[^`]*`|//.*)?$",
    "rust": r"^\s*(?P<w>pub(?:\([^)]*\))?\s+)?(?P<n>\w+)\s*:\s*(?P<t>.+?),?\s*(?://.*)?$",
}
_FIELD |= {"tsx": _FIELD["typescript"], "javascript": _FIELD["typescript"], "jsx": _FIELD["typescript"], "c": _FIELD["cpp"]}
_FIELDS = {k: re.compile(v) for k, v in _FIELD.items()}
_NOT_TYPES = {"return", "throw", "package", "import", "else", "case", "goto", "assert", "yield", "await", "using", "typedef", "friend", "delete", "extends", "implements", "class", "struct", "enum", "interface", "namespace", "public", "private", "protected"}
_ACCESS = re.compile(r"\b(private|protected|internal|fileprivate)\b")
_HEAD_FIELD = {"kotlin": re.compile(r"((?:private|protected|internal|override)\s+)*\b(?:val|var)\s+(\w+)\s*:\s*([^,()=]+(?:<[^()]*>)?)"), "scala": re.compile(r"((?:private|protected|override)\s+)*\b(?:val|var)\s+(\w+)\s*:\s*([^,()=]+(?:\[[^()]*\])?)")}
_PROMOTED = {"typescript": re.compile(r"\b((?:(?:public|private|protected|readonly)\s+)+)(\w+)\??\s*:\s*([^,)=]+(?:<[^()]*?>)?)"), "php": re.compile(r"\b((?:(?:public|private|protected|readonly)\s+)+)(\??[\w\\|]+)\s+\$(\w+)")}
_PROMOTED["tsx"] = _PROMOTED["typescript"]


def _field(name: str, typ: str, line: int, words: str = "", **more: object) -> dict:
    out = {"name": name, "type": " ".join(typ.split())[:100], "line": line} | {k: v for k, v in more.items() if v}
    if m := _ACCESS.search(words):
        out["access"] = "private" if m[1] == "fileprivate" else m[1]
    if re.search(r"\bstatic\b", words):
        out["static"] = True
    if re.search(r"\b(?:final|readonly|const)\b", words):
        out["const"] = True
    return out


def describe(out: ParsedFile, lines: list[str], fields_set: dict[int, dict[str, str | None]]) -> None:
    """``fields_set`` holds what each function assigns, fields with a leading dot."""
    lang = out.language
    inside: dict[int, list[int]] = {}
    for i, s in enumerate(out.symbols):
        if s.parent is not None:
            inside.setdefault(s.parent, []).append(i)
        if s.kind in FUNCTION_KINDS and s.parent is not None and (out.symbols[s.parent].kind in TYPE_KINDS or out.symbols[s.parent].kind == "impl"):
            _method(s, lang)
    for i, s in enumerate(out.symbols):
        if s.kind not in TYPE_KINDS or s.kind in ("table", "message", "model", "type") and lang != "go":
            continue
        if m := re.search(r"\b" + re.escape(s.name) + r"\s*(?:<([^<>]*(?:<[^<>]*>[^<>]*)*)>|\[([^\[\]]*)\])", s.signature):
            names = [re.match(r"\s*(?:in\s+|out\s+|reified\s+|const\s+|')*(\w+)", x) for x in re.split(r",(?![^<\[]*[>\]])", m[1] or m[2] or "")]
            if found := [x[1] for x in names if x and (lang != "python" or x[1][:1].isupper())]:
                s.meta["generics"] = found[:8]
        got = _python(out, i, s, lines, inside, fields_set) if lang == "python" else _ruby(out, s, lines, inside.get(i, [])) if lang == "ruby" else _declared(out, s, lines, inside.get(i, []), lang)
        unique = {f["name"]: f for f in reversed(got)}
        if unique:
            s.meta["attrs"] = sorted(unique.values(), key=lambda f: f["line"])[:MAX_FIELDS]
        if lang == "rust" and s.kind == "enum":
            _variants(s, lines)


def _method(s, lang: str) -> None:  # noqa: ANN001
    marks = " ".join(s.meta.get("decorators", ()))
    head = s.signature.split("(")[0]
    if lang == "python":
        if m := re.search(r"@(staticmethod|classmethod|property|cached_property|functools\.cached_property)\b", marks):
            s.meta["member"] = {"staticmethod": "static", "classmethod": "class"}.get(m[1], "property")
        if s.name[:1] == "_" and not s.name.endswith("__"):
            s.meta["access"] = "private"
        return
    if re.search(r"\bstatic\b", head) or lang == "rust" and not re.search(r"\(\s*&?\s*(?:'\w+\s+)?(?:mut\s+)?self\b", s.signature):
        s.meta["member"] = "static"
    if m := _ACCESS.search(head):
        s.meta["access"] = "private" if m[1] == "fileprivate" else m[1]


def _own_lines(s, lines: list[str], members: list, lang: str) -> list[tuple[int, str]]:  # noqa: ANN001
    """The lines of a class that belong to none of its members."""
    if s.start_line == s.end_line and s.start_line <= len(lines):  # class A { int x; void f() {} }
        inner = lines[s.start_line - 1].partition("{")[2].rpartition("}")[0]
        inner = re.sub(r"\{\s*(?:get|set)[^{}]*\}", ";", inner)
        while re.search(r"\{[^{}]*\}", inner):
            inner = re.sub(r"[^;{}]*\{[^{}]*\}", ";", inner)
        parts = re.split(r",(?![^<(]*[>)])" if lang == "rust" else ";", inner)
        return [(s.start_line, " " + x.strip() + ("" if lang in ("go", "rust") else ";")) for x in parts if x.strip()]
    taken = set()
    for m in members:
        taken.update(range(m.start_line, m.end_line + 1))
    return [(n, lines[n - 1]) for n in range(s.start_line + 1, min(s.end_line, s.start_line + MAX_LINES, len(lines)) + 1) if n not in taken]


def _declared(out: ParsedFile, s, lines: list[str], members: list[int], lang: str) -> list[dict]:  # noqa: ANN001
    rx, found = _FIELDS.get(lang), []
    if rx is None or lang in ("rust", "go") and s.kind != "struct" or s.kind == "enum" and lang not in ("java", "kotlin"):
        return found
    if head := _HEAD_FIELD.get(lang):
        text = " ".join(lines[s.start_line - 1: min(s.end_line, s.start_line + 40)]).split("{")[0]
        found += [_field(m[2], m[3], s.start_line, m[0], set_in="parameters") for m in head.finditer(text)]
    depth, access = 0, "private" if lang == "cpp" and s.kind == "class" else ""
    for n, ln in _own_lines(s, lines, [out.symbols[i] for i in members if out.symbols[i].kind != "variable"], lang):
        if len(ln) > 400:
            continue
        if lang == "csharp":
            ln = re.sub(r"\{\s*(?:(?:private|protected|internal)\s+)?(?:get|set|init)\b.*", ";", ln)
        if lang == "cpp" and (m := re.match(r"\s*(public|private|protected)\s*:", ln)):
            access, ln = "" if m[1] == "public" else m[1], ln[m.end():]
        if depth == 0 and (m := rx.match(ln)):
            typ, words = (m["t"] or "").strip(), (m.groupdict().get("w") or "")
            if typ.split(" ")[0] not in _NOT_TYPES and m["n"] not in _NOT_TYPES and ("(" not in typ or lang in ("go", "rust", "typescript", "tsx", "kotlin", "swift")):
                for name in re.split(r"\s*,\s*", m["n"]):
                    f = _field(name, typ, n, words)
                    if lang == "rust" and not words or lang == "go" and not name[:1].isupper() or name[0] == "#":
                        f["access"] = "private"
                    elif access:
                        f["access"] = access
                    found.append(f)
        elif depth == 0 and lang == "go" and (m := re.match(r"^\s+\*?((?:\w+\.)?([A-Z]\w*))\s*(?:`.*)?$", ln)):
            found.append(_field(m[2], m[1], n, embedded=True))
        bare = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|//.*", "", ln)
        depth = max(0, depth + bare.count("{") - bare.count("}") + bare.count("(") - bare.count(")"))
    if rx := _PROMOTED.get(lang):  # constructor(private readonly orders: Orders)
        for i in members:
            m = out.symbols[i]
            if m.kind == "constructor":
                text = " ".join(lines[m.start_line - 1: min(m.end_line, m.start_line + 30)]).split("{")[0]
                found += [_field(x[3] if lang == "php" else x[2], x[2] if lang == "php" else x[3], m.start_line, x[1], set_in="constructor") for x in rx.finditer(text)]
    return found


def _python(out: ParsedFile, i: int, s, lines: list[str], inside: dict[int, list[int]], fields_set: dict) -> list[dict]:  # noqa: ANN001
    members = [out.symbols[k] for k in inside.get(i, [])]
    own = _own_lines(s, lines, members, "python")
    first = next((ln for _, ln in own if ln.strip() and not ln.lstrip().startswith(("#", '"', "'", "@", ")"))), "")
    pad = first[: len(first) - len(first.lstrip())]
    found = []
    for n, ln in own if pad else ():
        if len(ln) < 400 and ln.startswith(pad) and ln[len(pad):len(pad) + 1] not in (" ", "\t") and (m := re.match(r"([A-Za-z_]\w*)\s*(?::\s*([^=]+?))?\s*(=(?!=)|$)", ln[len(pad):])) and (m[2] or m[3]) and m[1] not in ("else", "try", "finally", "return"):
            given = re.search(r"=\s*(?:\w+\(\s*(?:default\s*=\s*)?)?[\"'](/[^\"'\s]{0,80})[\"']", ln)  # what a setting is when nobody changes it
            found.append(_field(m[1], m[2] or "", n, static=not m[2] or "ClassVar" in m[2], value=given[1] if given else ""))
    for k in inside.get(i, []):
        m = out.symbols[k]
        if m.kind != "constructor":
            continue
        types = m.meta.get("types", {})
        for name in fields_set.get(k, {}):
            if name[:1] == ".":
                at = next((n for n in range(m.start_line, min(m.end_line, len(lines)) + 1) if re.match(rf"\s*self\.{re.escape(name[1:])}\b", lines[n - 1])), m.start_line)
                stated = re.match(r"\s*self\.\w+\s*:\s*([^=]{1,200}?)\s*(?:=|$)", lines[at - 1])
                found.append(_field(name[1:], stated[1] if stated else types.get(name, ""), at, set_in="constructor"))
    for f in found:
        if f["name"][0] == "_" and not f["name"].endswith("__"):
            f["access"] = "private"
    return found


def _ruby(out: ParsedFile, s, lines: list[str], members: list[int]) -> list[dict]:  # noqa: ANN001
    found = []
    for n, ln in _own_lines(s, lines, [out.symbols[k] for k in members], "ruby"):
        if m := re.match(r"\s*attr_(?:accessor|reader|writer)\s+(.*)", ln[:400]):
            found += [_field(x, "", n) for x in re.findall(r":(\w+)", m[1])]
    known = {f["name"] for f in found}
    for m in (out.symbols[k] for k in members if out.symbols[k].name == "initialize"):
        for n in range(m.start_line, min(m.end_line, len(lines)) + 1):
            if (x := re.match(r"\s*@(\w+)\s*(?:\|\|)?=(?!=)", lines[n - 1])) and x[1] not in known:
                known.add(x[1])
                found.append(_field(x[1], "", n, set_in="constructor", access="private"))
    return found


def _variants(s, lines: list[str]) -> None:  # noqa: ANN001
    text = "\n".join(re.sub(r"//.*", "", ln[:300]) for ln in lines[s.start_line - 1: min(s.end_line, s.start_line + 400)]).partition("{")[2]
    found: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"(?:^|[,{\n])\s*(?:#\[[^\]]*\]\s*)*([A-Z]\w*)\s*(?:\(([^()]*(?:\([^()]*\)[^()]*)*)\)|\{([^{}]*)\})", text):
        if m[2] is not None:
            parts = [x.strip() for x in re.split(r",(?![^<(]*[>)])", m[2]) if x.strip()]
            found[m[1]] = {str(k): re.sub(r"^#\[[^\]]*\]\s*", "", x)[:100] for k, x in enumerate(parts)}
        else:
            found[m[1]] = {x[1]: x[2].strip()[:100] for x in re.finditer(r"(\w+)\s*:\s*([^,<]+(?:<[^{}]*?>)?)", m[3])}
    if found:
        s.meta["variants"] = dict(list(found.items())[:200])

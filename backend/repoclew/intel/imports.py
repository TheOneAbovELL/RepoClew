"""Import extraction, one small function per language family."""

from __future__ import annotations

import re
from collections.abc import Callable

from .model import ImportRef

_QUOTED = re.compile(r"""["'<`]([^"'>`\n]+)["'>`]""")


def _text(n) -> str:
    return n.text.decode("utf-8", "replace") if n is not None else ""


def _line(n) -> int:
    return n.start_point[0] + 1


def python(n) -> list[ImportRef]:
    if n.type == "import_statement":
        out = []
        for c in n.named_children:
            if c.type == "aliased_import":
                mod, alias = _text(c.child_by_field_name("name")), _text(c.child_by_field_name("alias"))
                out.append(ImportRef(mod, [], {alias: "*"}, _line(n)))
            elif c.type == "dotted_name":
                out.append(ImportRef(_text(c), [], {_text(c): "*"}, _line(n)))
        return out
    if n.type == "import_from_statement":
        mod_node = n.child_by_field_name("module_name")
        names, aliases = [], {}
        for c in n.children_by_field_name("name"):
            orig = _text(c.child_by_field_name("name")) if c.type == "aliased_import" else _text(c)
            local = _text(c.child_by_field_name("alias")) if c.type == "aliased_import" else orig
            names.append(orig)
            aliases[local] = orig
        if any(c.type == "wildcard_import" for c in n.children):
            names = ["*"]
        return [ImportRef(_text(mod_node), names, aliases, _line(n))]
    if n.type == "call" and (fn := n.child_by_field_name("function")) is not None and fn.end_byte - fn.start_byte < 40 and re.search(r"(^|\.)(import_module|__import__)$", _text(fn)):
        m = re.match(r"\(\s*[\"']([\w.]+)[\"']\s*[,)]", _text(n.child_by_field_name("arguments")))
        p = n.parent
        name = _text(p.child_by_field_name("left")) if p is not None and p.type == "assignment" else ""
        return [ImportRef(m[1], [], {name: "*"} if re.match(r"^\w+$", name) else {}, _line(n), "dynamic")] if m else []
    return []


def javascript(n) -> list[ImportRef]:
    if n.type in ("import_statement", "export_statement"):
        src = n.child_by_field_name("source")
        if src is None:
            return []
        names, aliases = [], {}
        stack = list(n.named_children)
        while stack:
            c = stack.pop()
            if c.type in ("import_specifier", "export_specifier"):
                orig = _text(c.child_by_field_name("name"))
                names.append(orig)
                aliases[_text(c.child_by_field_name("alias")) or orig] = orig
            elif c.type in ("namespace_import", "namespace_export"):
                aliases[_text(c.named_children[-1])] = "*"
            elif c.type == "identifier" and c.parent.type == "import_clause":
                names.append("default")
                aliases[_text(c)] = "default"
            else:
                stack.extend(c.named_children)
        return [ImportRef(_text(src).strip("\"'`"), names, aliases, _line(n), "reexport" if n.type == "export_statement" else "import")]
    if n.type == "call_expression":
        fn = n.child_by_field_name("function")
        if fn is not None and fn.end_byte - fn.start_byte < 8 and _text(fn) in ("require", "import"):
            m = re.match(r"\(\s*[\"'`]([^\"'`$\n]+)[\"'`]\s*[,)]", _text(n.child_by_field_name("arguments")))
            return [_loaded(n, m[1], "require" if _text(fn) == "require" else "dynamic")] if m else []
    return []


def _loaded(n, module: str, kind: str) -> ImportRef:
    """``require("x")`` and ``import("x")``: find the name that receives the module, or the part of it that is used."""
    child, p, part = n, n.parent, "*"
    for _ in range(8):  # await import(), lazy(() => import().then(m => ({default: m.Page}))), require("x").part
        if p is None:
            break
        if p.type == "member_expression" and p.child_by_field_name("object") == child:
            prop = _text(p.child_by_field_name("property"))
            if prop == "then":
                m = re.search(r"\bdefault\s*:\s*\w+\.(\w+)", _text(p.parent)[:600]) if p.parent is not None else None
                part = m[1] if m else part
            elif part == "*":
                part = prop
        elif p.type == "call_expression":
            called = _text(p.child_by_field_name("function"))[-40:]
            if re.search(r"(^|\.)(lazy|dynamic|loadable|lazyWithRetry)$", called):
                part = "default" if part == "*" else part
            elif not called.endswith(".then"):
                break
        elif p.type == "variable_declarator":
            target = p.child_by_field_name("name")
            if target.type == "identifier":
                return ImportRef(module, [], {_text(target): part}, _line(n), kind)
            if target.type == "object_pattern" and part == "*":
                pairs = re.findall(r"([\w$]+)(?:\s*:\s*([\w$]+))?\s*(?:=[^,}]*)?(?=[,}])", _text(target))
                return ImportRef(module, [a for a, _ in pairs], {b or a: a for a, b in pairs}, _line(n), kind)
            break
        elif p.type == "assignment_expression":
            left = _text(p.child_by_field_name("left"))[:80]
            if left in ("module.exports", "exports"):
                return ImportRef(module, [], {} if part == "*" else {"default": part}, _line(n), "reexport")
            if m := re.match(r"^(?:module\.)?exports\.([\w$]+)$", left):
                return ImportRef(module, [], {m[1]: part}, _line(n), "reexport")
            break
        elif p.type in ("pair", "spread_element") and p.parent is not None and p.parent.type == "object":  # module.exports = { pets: require("./pets") }
            top = p.parent.parent
            if top is None or top.type != "assignment_expression" or _text(top.child_by_field_name("left"))[:20] not in ("module.exports", "exports"):
                break
            return ImportRef(module, [], {_text(p.child_by_field_name("key")).strip("\"'"): part} if p.type == "pair" else {}, _line(n), "reexport")
        elif p.type not in ("await_expression", "parenthesized_expression", "arrow_function", "arguments"):
            break
        child, p = p, p.parent
    return ImportRef(module, [], {}, _line(n), kind)


def _dotted(n, strip: str) -> list[ImportRef]:
    """Java, Kotlin, Scala, C#: ``import a.b.C`` / ``import a.b.{C, D}`` / ``using X = a.b``."""
    raw = re.sub(rf"^\s*(?:global\s+)?{strip}\s+|\bstatic\s+|;\s*$", "", _text(n)).strip()
    alias = None
    if m := re.match(r"(\w+)\s*=\s*(.+)$", raw):
        alias, raw = m[1], m[2]
    if m := re.match(r"(.+?)\s+as\s+(\w+)$", raw):
        raw, alias = m[1], m[2]
    if m := re.match(r"(.+?)\.\{(.+)\}$", raw, re.S):
        names = [re.split(r"\s*(?:=>|as)\s*", x.strip())[0] for x in m[2].split(",")]
        return [ImportRef(m[1], names, {x: x for x in names}, _line(n))]
    raw = raw.replace("._", ".*")
    last = raw.rsplit(".", 1)[-1]
    if last == "*":
        return [ImportRef(raw[:-2], ["*"], {}, _line(n))]
    return [ImportRef(raw, [last], {alias or last: last}, _line(n))]


def csharp(n) -> list[ImportRef]:
    refs = _dotted(n, "using") if n.type == "using_directive" else []
    for r in refs:
        r.names, r.aliases = ["*"], {}
    return refs


def go(n) -> list[ImportRef]:
    if n.type != "import_spec":
        return []
    path = _text(n.child_by_field_name("path")).strip('"`')
    alias = _text(n.child_by_field_name("name")) or path.rsplit("/", 1)[-1]
    return [ImportRef(path, [], {alias: "*"}, _line(n))]


def php(n) -> list[ImportRef]:
    if n.type == "namespace_use_clause":
        raw = _text(n)
        m = re.match(r"(.+?)\s+as\s+(\w+)$", raw)
        path, alias = (m[1], m[2]) if m else (raw, raw.rsplit("\\", 1)[-1])
        if n.parent is not None and n.parent.type == "namespace_use_group":  # use Acme\Shared\{A, B as C};
            before = next((_text(c) for c in n.parent.parent.named_children if c.type == "namespace_name"), "") if n.parent.parent is not None else ""
            path = f"{before}\\{re.sub(r'^(function|const) ', '', path)}" if before else path
        return [ImportRef(path.lstrip("\\"), [path.rsplit("\\", 1)[-1]], {alias: path.rsplit("\\", 1)[-1]}, _line(n))]
    if n.type.startswith(("require", "include")) and n.type.endswith("_expression"):
        m = _QUOTED.search(_text(n))
        return [ImportRef("./" + m[1].lstrip("/"), ["*"], {}, _line(n), "include")] if m else []
    return []


def ruby(n) -> list[ImportRef]:
    if n.type == "call" and _text(n.child_by_field_name("method")) in ("require", "require_relative", "load"):
        m = _QUOTED.search(_text(n))
        rel = _text(n.child_by_field_name("method")) == "require_relative"
        return [ImportRef(("./" if rel and not m[1].startswith(".") else "") + m[1], ["*"], {}, _line(n))] if m else []
    return []


def c_family(n) -> list[ImportRef]:
    if n.type != "preproc_include":
        return []
    p = n.child_by_field_name("path")
    local = p is not None and p.type == "string_literal"
    return [ImportRef(("./" if local else "") + _text(p).strip('"<> '), ["*"], {}, _line(n), "include")]


def rust(n) -> list[ImportRef]:
    if n.type == "mod_item" and n.child_by_field_name("body") is None:
        name = _text(n.child_by_field_name("name"))
        return [ImportRef(f"mod::{name}", [], {name: "*"}, _line(n), "mod")]
    if n.type == "extern_crate_declaration":  # pub extern crate grep_cli as cli
        name = _text(n.child_by_field_name("name"))
        return [ImportRef(name, [], {_text(n.child_by_field_name("alias")) or name: "*"}, _line(n), "extern")] if name else []
    if n.type != "use_declaration":
        return []
    raw = _text(n.child_by_field_name("argument"))
    out: list[ImportRef] = []

    def expand(prefix: str, body: str, level: int = 0) -> None:
        if level > 12:
            return
        depth, cur, parts = 0, "", []
        for ch in body:
            depth += (ch == "{") - (ch == "}")
            if ch == "," and depth == 0:
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        for part in filter(None, (p.strip() for p in [*parts, cur])):
            if m := re.match(r"(.*?)(?:::)?\{(.*)\}$", part, re.S):
                expand("::".join(filter(None, [prefix, m[1]])), m[2], level + 1)
                continue
            orig, _, alias = part.partition(" as ")
            full = "::".join(filter(None, [prefix, orig.strip()]))
            mod, _, name = full.rpartition("::")
            out.append(ImportRef(mod or full, [name], {} if name == "*" else {alias.strip() or name: name if mod else "*"}, _line(n)))

    expand("", raw)
    return out


def swift(n) -> list[ImportRef]:
    return [ImportRef(_text(n).split()[-1], ["*"], {}, _line(n))] if n.type == "import_declaration" else []


def dart(n) -> list[ImportRef]:
    if n.type not in ("library_import", "library_export", "part_directive"):
        return []
    m = _QUOTED.search(_text(n))
    alias = re.search(r"\bas\s+(\w+)", _text(n))
    if not m:
        return []
    mod = m[1] if re.match(r"(package|dart):|\.", m[1]) else "./" + m[1]
    return [ImportRef(mod, ["*"], {alias[1]: "*"} if alias else {}, _line(n))]


def r_lang(n) -> list[ImportRef]:
    if n.type == "call" and (fn := _text(n.child_by_field_name("function"))) in ("library", "require", "source"):
        arg = _text(n.child_by_field_name("arguments")).strip("() ").split(",")[0].strip("\"' ")
        return [ImportRef(("./" if fn == "source" else "") + arg, ["*"], {}, _line(n))] if arg else []
    return []


def bash(n) -> list[ImportRef]:
    if n.type == "command" and _text(n.child_by_field_name("name")) in ("source", "."):
        arg = n.child_by_field_name("argument")
        path = re.sub(r"^.*\$[^/]*/", "./", _text(arg).strip("\"'"))
        return [ImportRef(path if path.startswith((".", "/")) else "./" + path, ["*"], {}, _line(n), "source")] if arg else []
    return []


def powershell(n) -> list[ImportRef]:
    if n.type != "command":
        return []
    raw = _text(n)
    m = re.match(r"\.\s+[\"']?([^\"'\s]+\.ps1)|Import-Module\s+[\"']?([^\"'\s]+)", raw, re.I)
    if not m:
        return []
    path = (m[1] or m[2]).replace("\\", "/")
    return [ImportRef(re.sub(r"^\$PSScriptRoot/", "./", path), ["*"], {}, _line(n), "source")]


def lua(n) -> list[ImportRef]:
    if n.type == "function_call" and _text(n.child_by_field_name("name")) == "require":
        m = _QUOTED.search(_text(n))
        stmt = n.parent.parent if n.parent is not None else None
        target = re.match(r"(\w+)\s*=", _text(stmt)) if stmt is not None else None
        return [ImportRef(m[1].replace(".", "/"), [], {target[1]: "*"} if target else {}, _line(n), "require")] if m else []
    return []


def html(n) -> list[ImportRef]:
    if n.type in ("start_tag", "self_closing_tag"):
        raw = _text(n)
        m = re.match(r"<(script|link|img|iframe)\b[^>]*?\b(?:src|href)\s*=\s*[\"']([^\"']+)", raw, re.S | re.I)
        if m and not re.match(r"(https?:)?//|data:|#", m[2]):
            return [ImportRef("./" + m[2].split("?")[0].lstrip("./"), [], {}, _line(n), "asset")]
        if m:
            return [ImportRef(m[2], [], {}, _line(n), "asset")]
    return []


def css(n) -> list[ImportRef]:
    if n.type == "import_statement" and (m := re.search(r"[\"'(]([^\"')]+)", _text(n).replace("url(", ""))):
        return [ImportRef(m[1] if m[1].startswith((".", "http", "@")) else "./" + m[1], [], {}, _line(n))]
    return []


def proto(n) -> list[ImportRef]:
    if n.type == "import" and (m := _QUOTED.search(_text(n))):
        return [ImportRef(m[1], ["*"], {}, _line(n))]
    return []


def _by_type(kind: str, strip: str) -> Callable:
    return lambda n: _dotted(n, strip) if n.type == kind else []


IMPORTERS: dict[str, Callable] = {
    "python": python, "javascript": javascript, "jsx": javascript, "typescript": javascript, "tsx": javascript,
    "java": _by_type("import_declaration", "import"), "kotlin": _by_type("import_header", "import"),
    "scala": _by_type("import_declaration", "import"), "csharp": csharp, "go": go, "php": php, "ruby": ruby,
    "c": c_family, "cpp": c_family, "rust": rust, "swift": swift, "dart": dart, "r": r_lang, "bash": bash,
    "powershell": powershell, "lua": lua, "html": html, "css": css, "proto": proto,
}

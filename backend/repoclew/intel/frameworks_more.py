"""Web frameworks, stored data, screens and tests of Kotlin, Swift, Dart, Scala, Rust, C++, R and Lua.

``finish`` looks at one file while it is parsed. Routes become ``EndpointRef``. Where one function or class makes a router
that another one mounts, the router is called ``fn name`` or ``type Name`` and the place that mounts it is noted in
``mounts``, so that the linker can put the address together across files. A part of an address that is not written as
text makes the address uncertain and is shown as ``{}``.

``link_frameworks`` runs over all files at the end of linking and adds what needs more than one of them.
"""

from __future__ import annotations

import bisect
import posixpath
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .config_links import child, line_of, text_of, walk
from .model import FUNCTION_KINDS, CallRef, Edge, EndpointRef, ParsedFile, Symbol

if TYPE_CHECKING:
    from .linking import Found, Linker, SymRef

VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
MAX_ROUTES = 2000
MAX_STEPS = 200_000
MAX_DEPTH = 150


@dataclass(frozen=True)
class Base:
    """Where the routes at hand are added: a router, the address so far, and whether all of it is known."""

    router: str = ""
    prefix: tuple[str, ...] = ()
    unsure: bool = False
    method: str = ""

    def then(self, parts: list[str | None], **more: object) -> Base:
        return replace(self, prefix=(*self.prefix, *("{}" if p is None else p for p in parts)), unsure=self.unsure or None in parts, **more)


class Routes:
    """Adds routes and mounts to one file."""

    def __init__(self, out: ParsedFile, framework: str):
        self.out, self.framework, self.steps, self.count = out, framework, MAX_STEPS, 0
        self.order = sorted((s.start_line, -s.end_line, i) for i, s in enumerate(out.symbols) if s.kind in FUNCTION_KINDS)
        self.lines: set[int] = set()

    def around(self, line: int) -> int | None:
        """The innermost function around a line."""
        found = [i for a, b, i in self.order if a <= line <= -b] if len(self.order) < 3000 else []
        return found[-1] if found else None

    def add(self, base: Base, method: str, line: int, handler: str = "", symbol: int | None = None) -> None:
        if self.count >= MAX_ROUTES:
            return
        self.count += 1
        self.lines.add(line)
        self.out.endpoints.append(EndpointRef(method, address(base.prefix), line, handler, self.framework, base.router, self.around(line) if symbol is None else symbol, needs_mount=bool(base.router), unsure=base.unsure))

    def mount(self, base: Base, target: str, line: int) -> None:
        if self.count < MAX_ROUTES and target:
            self.count += 1
            self.out.mounts.append({"target": target, "prefix": address(base.prefix) if base.prefix else "", "on": base.router, "replaces": False, "line": line, "unsure": base.unsure, "expr": ""})

    def close(self) -> None:
        """``api.get("/x")`` looks like a request that a client sends. It is not one where it is a route."""
        if self.lines:
            self.out.http_calls = [h for h in self.out.http_calls if h.line not in self.lines]


def address(parts: tuple[str, ...]) -> str:
    return "/" + "/".join(p.strip("/") for p in parts if p.strip("/"))


def without_comments(src: bytes, root: object) -> str:
    out = bytearray(src)
    for n in walk(root):
        if "comment" in n.type:
            out[n.start_byte: n.end_byte] = re.sub(rb"[^\r\n]", b" ", src[n.start_byte: n.end_byte])
    return out.decode("utf-8", "replace")


def lines_in(text: str) -> Callable[[int], int]:
    """The line of a position. Counting from the start for each position would take quadratic time."""
    ends = [m.start() for m in re.finditer("\n", text)]
    return lambda at: bisect.bisect_left(ends, at) + 1


# ---- Kotlin: Ktor and Exposed ----------------------------------------------------------------------
_KTOR_OWN = {"call", "println", "respond", "respondText", "install", "listOf", "mapOf", "require", "check", "run", "with", "apply", "let", "also", "staticResources", "staticFiles", "openAPI", "swaggerUI"}


def _kotlin_text(n) -> str | None:  # noqa: ANN001
    """The value of a string without anything put into it."""
    if n is None or n.type != "string_literal" or any(c.type != "string_content" for c in n.named_children):
        return None
    return "".join(text_of(c) for c in n.named_children)


def _ktor(out: ParsedFile, root: object) -> None:
    r = Routes(out, "Ktor")

    def visit(n, base: Base | None, depth: int) -> None:  # noqa: ANN001
        r.steps -= 1
        if r.steps < 0 or depth > MAX_DEPTH:
            return
        if n.type == "function_declaration":
            kind = child(n, "receiver_type")
            base = Base(f"fn {text_of(child(n, 'simple_identifier'))}") if kind is not None and text_of(kind) in ("Route", "Routing", "RoutingBuilder", "io.ktor.server.routing.Route") else None
        if n.type != "call_expression" or not n.named_child_count:
            for c in n.named_children:
                visit(c, base, depth + 1)
            return
        callee, suffix = n.named_children[0], child(n, "call_suffix")
        name = text_of(callee) if callee.type == "simple_identifier" else ""
        given = child(suffix, "value_arguments") if suffix is not None else None
        items = [c.named_children[-1] for c in given.named_children if c.type == "value_argument" and c.named_child_count] if given is not None else []
        block = child(suffix, "annotated_lambda", "lambda_literal") if suffix is not None else None
        inner = base
        if name == "routing" and block is not None:
            inner = Base()
        elif base is not None and name == "route":
            method = re.search(r"\bHttpMethod\.(\w+)", text_of(items[1])) if len(items) > 1 else None
            inner = base.then([_part(_kotlin_text(items[0]))] if items else [], method=method[1].upper() if method else base.method)
        elif base is not None and name == "method" and items:
            inner = replace(base, method=text_of(items[0]).rsplit(".", 1)[-1].upper()[:10])
        elif base is not None and name in VERBS | {"webSocket", "sse", "handle"} and (block is not None or items):
            method = (base.method or "ANY") if name == "handle" else name.upper() if name in VERBS else "GET"
            r.add(base.then([_part(_kotlin_text(items[0]))] if items and name != "handle" else []), method, line_of(n))
            inner = None
        elif base is not None and name and name not in _KTOR_OWN and name[0].islower() and block is None:
            r.mount(base, f"fn:{name}", line_of(n))
        for c in n.named_children:
            visit(c, inner, depth + 1)

    def _part(value: str | None) -> str | None:
        return None if value is None else re.sub(r"\{(\w+)(?:\?|\.\.\.)\}", r"{\1}", value).replace("{...}", "{rest}")

    visit(root, None, 0)
    r.close()


_COLUMN = re.compile(r"^[ \t]*(?:override\s+)?val\s+(\w+)\s*(?::[^=\n]{1,120})?=\s*(\w+)(?:<[^>\n]{0,80}>)?\(\s*\"([\w.]+)\"(?:\s*,\s*([A-Z]\w*))?(.*)", re.M)


def _exposed(out: ParsedFile, text: str) -> None:
    lines = text.split("\n")
    for s in out.symbols:
        if s.kind != "object" or not (m := re.search(r":\s*(?:\w+\.)*(?:(?:Int|Long|UInt|ULong|UUID|Composite)?IdTable(?:<[^>\n]*>)?|Table)\(\s*(?:name\s*=\s*)?(?:\"(\w+)\")?", "\n".join(lines[s.start_line - 1: s.start_line + 2])[:600])):
            continue
        fields, refs = [], []
        for c in _COLUMN.finditer("\n".join(lines[s.start_line: min(s.end_line, s.start_line + 400)])):
            fields.append({"name": c[3], "type": c[2]})
            if c[2] in ("reference", "optReference") and c[4]:
                refs.append(c[4])
            refs += re.findall(r"\.references\(\s*([A-Z]\w*)\.", c[5][:400])
        s.meta.update(model=True, table=m[1] or s.name, fields=fields[:60], refs=[x for x in dict.fromkeys(refs) if x != s.name])


def _kotlin(out: ParsedFile, src: bytes, root: object) -> None:
    if b"ktor" in src or b"routing" in src:
        _ktor(out, root)
    if b"Table(" in src:
        _exposed(out, without_comments(src, root))


# ---- Swift: Vapor and Fluent -------------------------------------------------------------------------
def _swift_text(n) -> str | None:  # noqa: ANN001
    if n is None or n.type != "line_string_literal" or any(c.type != "line_str_text" for c in n.named_children):
        return None
    return "".join(text_of(c) for c in n.named_children)


class _Vapor:
    def __init__(self, out: ParsedFile):
        self.out, self.r = out, Routes(out, "Vapor")
        self.classes = [(s.start_line, s.end_line, s.name) for s in out.symbols if s.kind in ("class", "struct") and "RouteCollection" in s.bases]
        self.known: dict[str, set[str]] = defaultdict(set)

    def _arguments(self, call) -> tuple[list[tuple[str, object]], object]:  # noqa: ANN001
        """([(label, value)], trailing closure)."""
        suffix = child(call, "call_suffix")
        box = child(suffix, "value_arguments") if suffix is not None else None
        items = []
        for a in box.named_children if box is not None else ():
            if a.type == "value_argument" and (value := a.child_by_field_name("value")) is not None:
                items.append((text_of(a.child_by_field_name("name")), value))
        return items, child(suffix, "lambda_literal") if suffix is not None else None

    def base(self, n, env: dict[str, Base], depth: int = 0) -> Base | None:  # noqa: ANN001
        """The router that an expression stands for."""
        if n is None or depth > 20:
            return None
        if n.type == "simple_identifier":
            return env.get(text_of(n))
        if n.type in ("try_expression", "await_expression"):
            return self.base(n.named_children[-1], env, depth + 1)
        if n.type == "navigation_expression":
            return self.base(n.child_by_field_name("target"), env, depth + 1) if text_of(n.child_by_field_name("suffix")) == ".routes" else None
        if n.type == "call_expression" and (callee := n.named_children[0]).type == "navigation_expression" and text_of(callee.child_by_field_name("suffix")) == ".grouped":
            before = self.base(callee.child_by_field_name("target"), env, depth + 1)
            return before and before.then(self._path(self._arguments(n)[0]))
        return None

    @staticmethod
    def _path(items: list[tuple[str, object]]) -> list[str | None]:
        out: list[str | None] = []
        for label, value in items:
            if label or value.type == "lambda_literal":
                continue
            part = _swift_text(value)
            if part is None and value.type != "line_string_literal" and re.search(r"middleware|authenticator|guard|sessions?\b", text_of(value)[:200], re.I):
                continue
            out.append(None if part is None else "{rest}" if part in ("*", "**") else re.sub(r"^:(\w+)$", r"{\1}", part))
        return out

    def visit(self, n, env: dict[str, Base], depth: int = 0) -> None:  # noqa: ANN001
        self.r.steps -= 1
        if self.r.steps < 0 or depth > MAX_DEPTH:
            return
        if n.type == "function_declaration":
            env, name, line = {}, text_of(n.child_by_field_name("name")), line_of(n)
            for p in n.named_children:
                if p.type == "parameter" and (m := re.search(r"(\w+)\s*:\s*(?:any\s+|some\s+|inout\s+)?(Application|RoutesBuilder|Routes)\b", text_of(p)[:200])):
                    holder = next((c for a, b, c in reversed(self.classes) if a <= line <= b), "")
                    env[m[1]] = Base("" if m[2] == "Application" else f"type {holder}" if name == "boot" and holder else m[1])
        elif n.type == "property_declaration" and (value := n.child_by_field_name("value")) is not None and (name := text_of(n.child_by_field_name("name"))):
            made = self.base(value, env)
            if made is None and re.match(r"(?:try\s+)?(?:await\s+)?Application(?:\.make)?\(", text_of(value)[:60]):
                made = Base()
            if made is not None:
                env[name] = made
                if not made.router:
                    self._give(name, made, line_of(n))
                return
        elif n.type == "call_expression" and self._call(n, env, depth):
            return
        for c in n.named_children:
            self.visit(c, env, depth + 1)

    def _give(self, name: str, made: Base, line: int) -> None:
        """A function that takes routers gets this variable: ``orderRoutes(api)``."""
        self.known[name].add(address(made.prefix))
        self.out.prefixes[name] = address(made.prefix)
        if made.unsure or len(self.known[name]) > 1:  # the same name for two routers
            self.out.wires.append({"kind": "router", "line": line, "on": name, "unsure": True, "expr": ""})

    def _call(self, n, env: dict[str, Base], depth: int) -> bool:  # noqa: ANN001
        callee = n.named_children[0]
        if callee.type != "navigation_expression" or (base := self.base(callee.child_by_field_name("target"), env)) is None:
            return False
        name, (items, block) = text_of(callee.child_by_field_name("suffix")).lstrip("."), self._arguments(n)
        line = n.end_point[0] + 1 if block is None and n.end_point[0] == callee.end_point[0] else callee.end_point[0] + 1
        if name in VERBS or name in ("on", "webSocket"):
            method = name.upper() if name in VERBS else "GET"
            if name == "on" and items:
                method, items = text_of(items[0][1]).lstrip(".").rsplit(".", 1)[-1].upper()[:10], items[1:]
            used = next((text_of(v)[:120] for label, v in items if label == "use"), "")
            self.r.add(base.then(self._path(items)), method, line, re.sub(r"^self\.", "", used) if re.fullmatch(r"[\w.]+", used) else "")
            return True
        if name == "group" and block is not None:
            inner = re.match(r"\{\s*\(?\s*(\w+)[^{}]{0,80}?\bin\b", text_of(block)[:200])
            self.visit(block, env | ({inner[1]: base.then(self._path(items))} if inner else {}), depth + 1)
            return True
        if name == "register" and items and items[0][0] == "collection":
            made = re.match(r"(?:\w+\.)*([A-Z]\w*)\s*\(", text_of(items[0][1])[:200])
            self.r.mount(base, f"type:{made[1]}" if made else "", line)
            return True
        return False


_FLUENT = re.compile(r"@(ID|Field|OptionalField|Timestamp|Enum|OptionalEnum|Group|Parent|OptionalParent|Children|OptionalChild|Siblings)\b(?:\(([^\n]*)\))?\s+(?:public\s+|private\s+)?var\s+(\w+)\s*:\s*\[?([\w.]+)")


def _swift(out: ParsedFile, src: bytes, root: object) -> None:
    if b"RoutesBuilder" in src or b"Vapor" in src or b"Application" in src:
        v = _Vapor(out)
        v.visit(root, {})
        v.r.close()
    if b"Model" in src and b"schema" in src:
        lines = without_comments(src, root).split("\n")
        for s in out.symbols:
            body = "\n".join(ln[:400] for ln in lines[s.start_line - 1: min(s.end_line, s.start_line + 400)]) if s.kind in ("class", "struct") and "Model" in s.bases else ""
            if m := re.search(r"\bstatic\s+let\s+schema\s*(?::\s*String\s*)?=\s*\"([^\"\\]+)\"", body):
                found = _FLUENT.findall(body)
                key = lambda given, name: k[1] if (k := re.search(r"key:\s*\"([\w.]+)\"", given)) else name  # noqa: E731
                s.meta.update(model=True, table=m[1], fields=[{"name": key(given, name), "type": typ} for kind, given, name, typ in found if kind not in ("Children", "OptionalChild", "Siblings")][:60],
                              refs=[t for t in dict.fromkeys(typ for kind, _, _, typ in found if kind in ("Parent", "OptionalParent", "Children", "OptionalChild", "Siblings")) if t != s.name])


# ---- Dart: shelf_router and go_router -------------------------------------------------------------------
def _dart_text(n) -> str | None:  # noqa: ANN001
    m = re.fullmatch(r"r?(['\"])([^'\"\\]*)\1", text_of(n)[:500]) if n is not None else None
    return m[2] if m and (text_of(n)[0] == "r" or "$" not in m[2]) else None


def _dart_arguments(selector) -> list[tuple[str, list]]:  # noqa: ANN001
    """(label, nodes of the value) of each argument."""
    box = child(selector, "argument_part") if selector.type != "argument_part" else selector
    box = child(box, "arguments") if box is not None else None
    out = []
    for a in box.named_children if box is not None else ():
        label = child(a, "label") if a.type == "named_argument" else None
        out.append((text_of(label).strip(" :"), [c for c in a.named_children if c.type != "label"]))
    return out


def _shelf_path(raw: str | None) -> str | None:
    return None if raw is None else re.sub(r"<(\w+)(?:\|[^<>]*)?>", r"{\1}", raw)


def _shelf(out: ParsedFile, src: bytes, root: object) -> None:
    r, text = Routes(out, "shelf"), without_comments(src, root)
    line_at = lines_in(text)
    made = set(re.findall(r"\b(\w+)\s*=\s*(?:shelf_router\.)?Router\(", text))
    classes = [(s.start_line, s.end_line, s.name) for s in out.symbols if s.kind == "class"]
    served = set(re.findall(r"\b(?:serve|addHandler|add)\(\s*(\w+)\b", text))
    symbols = sorted((s.start_line, i) for i, s in enumerate(out.symbols) if s.kind in FUNCTION_KINDS)

    def owner(line: int) -> str:
        return next((name for a, b, name in reversed(classes) if a <= line <= b), "")

    def base_of(var: str, line: int) -> Base:
        inside = owner(line)
        return Base(f"type {inside}" if inside else "" if var in served else var)

    methods = {(out.symbols[s.parent].name, s.name) for s in out.symbols if s.parent is not None}

    def target(nodes: list) -> str:
        m = re.match(r"(?:const\s+|new\s+)?([A-Z]\w*)\(", raw := "".join(text_of(x) for x in nodes)[:200])
        return f"type:{m[1]}" if m else raw.split(".")[0] if re.fullmatch(r"\w+(?:\.call)?", raw) else ""

    def use(var: str, name: str, args: list, line: int) -> None:
        if r.count >= MAX_ROUTES:
            return
        if name in VERBS | {"all"} and len(args) > 1:
            handler = "".join(text_of(x) for x in args[1][1])[:120]
            handler = f"{owner(line)}.{handler}" if (owner(line), handler) in methods else handler
            r.add(base_of(var, line).then([_shelf_path(_dart_text(args[0][1][0] if args[0][1] else None))]), "ANY" if name == "all" else name.upper(), line, handler if re.fullmatch(r"[\w.]+", handler) else "")
        elif name == "mount" and len(args) == 2:
            r.mount(base_of(var, line).then([_shelf_path(_dart_text(args[0][1][0] if args[0][1] else None))]), target(args[1][1]), line)

    for n in walk(root):
        kids = n.named_children
        if n.type == "annotation" and (m := re.match(r"@Route(?:\.(get|post|put|patch|delete|head|options|all|mount))?\(\s*(?:'(\w+)'\s*,\s*)?r?'([^']*)'", text_of(n)[:300])):
            line = n.end_point[0] + 1
            idx = next((i for at, i in symbols if line <= at <= line + 10), None)
            if idx is not None and m[1] != "mount" and (m[1] or m[2]):
                r.add(Base(f"type {owner(line)}").then([_shelf_path(m[3])]), "ANY" if m[1] == "all" else (m[1] or m[2]).upper(), out.symbols[idx].start_line, out.symbols[idx].name, idx)
            continue
        var = ""
        for i, c in enumerate(kids):
            if c.type == "identifier":
                var = text_of(c)
            elif c.type == "selector" and var in made and i + 1 < len(kids) and (step := child(c, "unconditional_assignable_selector")) is not None and kids[i + 1].type == "selector":
                use(var, text_of(step).lstrip("."), _dart_arguments(kids[i + 1]), line_of(c))
            elif c.type == "cascade_section" and (step := child(c, "cascade_selector")) is not None:
                name = text_of(child(n, "identifier")) if n.type == "initialized_variable_definition" else next((text_of(x) for x in kids if x.type == "identifier"), "")
                if name in made or name == "Router":
                    use(name, text_of(step), _dart_arguments(c), line_of(c))
    for m in re.finditer(r"\b(?:serve|addHandler)\(\s*(?:const\s+)?([A-Z]\w*)\([^()\n]{0,200}\)(?:\.\w+)?", text):  # serve(Api().router, ...)
        r.mount(Base(), f"type:{m[1]}", line_at(m.start()))
    r.close()


def _go_router(out: ParsedFile, root: object) -> None:
    r = Routes(out, "go_router page")

    def visit(n, base: Base, inside: bool, depth: int) -> None:  # noqa: ANN001
        r.steps -= 1
        if r.steps < 0 or depth > MAX_DEPTH:
            return
        kids = n.named_children
        for i, c in enumerate(kids):
            if c.type == "selector" and i and text_of(kids[i - 1])[:20] == "GoRoute":
                given = dict(_dart_arguments(c))
                path = _dart_text(given["path"][0]) if given.get("path") else None
                absolute = path is not None and path.startswith("/")
                here = (Base() if absolute else base).then([re.sub(r":(\w+)(?:\([^)]*\))?", r"{\1}", path) if path is not None else None])
                here = replace(here, unsure=here.unsure or not absolute and not inside)  # a part of a list that another file puts below something
                shown = " ".join(text_of(x) for x in given.get("builder") or given.get("pageBuilder") or ())[:4000]
                page = re.search(r"\bchild\s*:\s*(?:const\s+)?([A-Z]\w*)\(", shown) if "pageBuilder" in given else re.search(r"(?:=>|\breturn)\s*(?:const\s+)?([A-Z]\w*)\(", shown)
                if shown or "redirect" not in given:
                    r.add(here, "GET", line_of(kids[i - 1]), page[1] if page else "")
                for x in given.get("routes", ()):
                    visit(x, here, True, depth + 1)
            else:
                visit(c, base, inside, depth + 1)

    visit(root, Base(), False, 0)
    r.close()


def _dart(out: ParsedFile, src: bytes, root: object) -> None:
    if b"shelf" in src:
        _shelf(out, src, root)
    if b"GoRoute(" in src:
        _go_router(out, root)


# ---- Scala: http4s, Akka HTTP and Pekko HTTP, Play -----------------------------------------------------------
def _scala_text(n) -> str | None:  # noqa: ANN001
    m = re.fullmatch(r"\"([^\"\\\n]*)\"", text_of(n)[:500]) if n is not None and n.type == "string" else None
    return m[1] if m else None


def _named_scope(n) -> str:  # noqa: ANN001
    """``Orders.routes`` for a value or method of a class. Empty outside one."""
    name, p = "", n
    while p is not None:
        if p.type in ("val_definition", "function_definition", "lazy_val_definition") and p.parent is not None and p.parent.type in ("template_body", "compilation_unit", "block") and (p.parent.type != "block"):
            name = text_of(p.child_by_field_name("name") or p.child_by_field_name("pattern"))[:80]
        elif p.type in ("class_definition", "object_definition", "trait_definition"):
            return f"{text_of(p.child_by_field_name('name'))}.{name}"
        p = p.parent
    return name


def _scala_targets(n, scope: str, depth: int = 0) -> list[str]:  # noqa: ANN001
    """The routers that an expression puts together: ``routes``, ``new Orders(db).routes``, ``a <+> b``."""
    if n is None or depth > 20:
        return []
    if n.type == "parenthesized_expression" and n.named_child_count == 1:
        return _scala_targets(n.named_children[0], scope, depth + 1)
    if n.type == "infix_expression" and text_of(n.child_by_field_name("operator")) in ("<+>", "~", "combineK"):
        return _scala_targets(n.child_by_field_name("left"), scope, depth + 1) + _scala_targets(n.child_by_field_name("right"), scope, depth + 1)
    if n.type == "identifier":
        return [f"own:{scope}.{text_of(n)}" if scope else f"own:{text_of(n)}"]
    if n.type == "field_expression":
        m = re.fullmatch(r"(?:new\s+)?(?:\w+\.)*([A-Z]\w*)(?:\[[^\]]*\])?(?:\((?:[^()]|\([^()]*\))*\))?", text_of(n.child_by_field_name("value"))[:300])
        return [f"type:{m[1]}.{text_of(n.child_by_field_name('field'))}"] if m else []
    return []


def _http4s(out: ParsedFile, root: object) -> None:
    r = Routes(out, "http4s")

    def steps(n) -> list[str | None] | None:  # noqa: ANN001
        parts: list[str | None] = []
        while n is not None and n.type == "infix_pattern":
            op, right = text_of(n.child_by_field_name("operator")), n.child_by_field_name("right")
            if op == "/":
                raw = text_of(right)[:200]
                m = re.fullmatch(r"\w+(?:\.\w+)*\(\s*(\w+).*\)", raw, re.S) or re.fullmatch(r"([a-z_]\w*)", raw)
                parts.insert(0, value if (value := _scala_text(right)) is not None else f"{{{m[1]}}}" if m else None)
            elif op not in (":?", "+&"):
                return None
            n = n.child_by_field_name("left")
        return parts if text_of(n) == "Root" else None

    for n in walk(root):
        if n.type == "case_clause":
            p = n.child_by_field_name("pattern")
            inner = p
            while inner is not None and inner.type == "infix_pattern" and text_of(inner.child_by_field_name("operator")) != "->":
                inner = inner.child_by_field_name("left")
            if inner is None or inner.type != "infix_pattern":
                continue
            methods = re.findall(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b", text_of(inner.child_by_field_name("left"))[:200])
            path = _path_of(p, inner, steps)
            if methods and path is not None:
                for m in dict.fromkeys(methods):
                    r.add(Base(_named_scope(n)).then(path), m, line_of(n))
        elif n.type == "call_expression" and text_of(n.child_by_field_name("function"))[:12] == "Router" and (box := n.child_by_field_name("arguments")) is not None:
            scope = _named_scope(n)
            for a in box.named_children:
                if a.type == "infix_expression" and text_of(a.child_by_field_name("operator")) == "->":
                    for t in _scala_targets(a.child_by_field_name("right"), scope.rpartition(".")[0]):
                        r.mount(Base(scope).then([_scala_text(a.child_by_field_name("left"))]), t, line_of(a))
        elif n.type == "field_expression" and text_of(n.child_by_field_name("field")) == "orNotFound":
            for t in _scala_targets(n.child_by_field_name("value"), _named_scope(n).rpartition(".")[0]):
                r.mount(Base(), t, line_of(n))
    r.close()


def _path_of(whole, arrow, steps: Callable) -> list[str | None] | None:  # noqa: ANN001
    """``GET -> Root / "a" / id :? Page(p)`` can be read as one chain in which the arrow stands innermost."""
    if whole is arrow or whole == arrow:
        return steps(arrow.child_by_field_name("right"))
    parts: list[str | None] = []
    n = whole
    while n is not None and n != arrow:
        op, right = text_of(n.child_by_field_name("operator")), n.child_by_field_name("right")
        if op == "/":
            raw = text_of(right)[:200]
            m = re.fullmatch(r"\w+(?:\.\w+)*\(\s*(\w+).*\)", raw, re.S) or re.fullmatch(r"([a-z_]\w*)", raw)
            parts.insert(0, value if (value := _scala_text(right)) is not None else f"{{{m[1]}}}" if m else None)
        elif op not in (":?", "+&"):
            return None
        n = n.child_by_field_name("left")
    first = steps(arrow.child_by_field_name("right"))
    return None if first is None else first + parts


_MATCHERS = {"Segment": "{segment}", "Segments": "{rest}", "Remaining": "{rest}", "RemainingPath": "{rest}", "LongNumber": "{number}", "IntNumber": "{number}", "JavaUUID": "{id}", "DoubleNumber": "{number}", "HexIntNumber": "{number}", "HexLongNumber": "{number}"}
_ENDS = {"pathEnd", "pathSingleSlash", "pathEndOrSingleSlash"}


def _akka(out: ParsedFile, src: bytes, root: object) -> None:
    r = Routes(out, "Pekko HTTP" if b"pekko" in src else "Akka HTTP")
    text = without_comments(src, root)
    line_at = lines_in(text)

    def matched(n) -> list[str | None]:  # noqa: ANN001
        if n.type == "infix_expression" and text_of(n.child_by_field_name("operator")) == "/":
            return matched(n.child_by_field_name("left")) + matched(n.child_by_field_name("right"))
        return [_scala_text(n) if n.type == "string" else _MATCHERS.get(text_of(n)[:40])]

    def directives(n, depth: int = 0) -> list[tuple[str, object]]:  # noqa: ANN001
        """``get``, ``path("x")`` and ``(get & path("x"))`` as (name, arguments)."""
        if n is None or depth > 20:
            return []
        if n.type == "identifier":
            return [(text_of(n), None)]
        if n.type == "call_expression":
            return [(text_of(n.child_by_field_name("function"))[:60], n.child_by_field_name("arguments"))]
        if n.type == "parenthesized_expression" and n.named_child_count == 1:
            return directives(n.named_children[0], depth + 1)
        if n.type == "infix_expression" and text_of(n.child_by_field_name("operator")) == "&":
            return directives(n.child_by_field_name("left"), depth + 1) + directives(n.child_by_field_name("right"), depth + 1)
        return []

    def visit(n, base: Base, state: str, depth: int) -> None:  # noqa: ANN001
        """``state``: "" outside a path, "open" below a pathPrefix, "whole" when the address is complete, "done" once it is noted."""
        r.steps -= 1
        if r.steps < 0 or depth > MAX_DEPTH:
            return
        if n.type in ("val_definition", "function_definition") and n.parent.type == "template_body":
            base, state = Base(_named_scope(n)), ""
        block = n.child_by_field_name("arguments") if n.type == "call_expression" else None
        if block is not None and block.type in ("block", "case_block"):
            found = directives(n.child_by_field_name("function"))
            known = [x for x in found if x[0] in VERBS | _ENDS | {"path", "pathPrefix"}]
            for name, given in known:
                parts = matched(given.named_children[0]) if given is not None and given.type == "arguments" and given.named_child_count else []
                if name in VERBS and not (name == "get" and given is not None):
                    base = replace(base, method=name.upper())
                elif name in ("path", "pathPrefix") and parts:
                    base, state = base.then(parts), "whole" if name == "path" else "open"
                elif name in _ENDS:
                    state = "whole"
            if known and base.method and state in ("whole", "open"):
                deeper = state == "open" and re.search(r"\b(?:path|pathEnd|pathPrefix|pathSingleSlash|pathEndOrSingleSlash)\b", text_of(block)[:20_000]) is not None
                if not deeper:  # what follows a pathPrefix without an end is not checked: the address can go on
                    r.add(replace(base, unsure=base.unsure or state == "open"), base.method, line_of(n))
                    return
            for c in block.named_children:
                if state != "done":
                    follow(c, base)
        for c in n.named_children:
            visit(c, base, state, depth + 1)

    def follow(n, base: Base) -> None:  # noqa: ANN001
        """A route that stands in another place: ``pathPrefix("api") { orders.routes ~ users }``."""
        if n.type in ("field_expression", "infix_expression") or n.type == "identifier" and n.parent.type == "block" and n.parent.named_child_count == 1:
            for t in _scala_targets(n, base.router.rpartition(".")[0]):
                r.mount(base, t, line_of(n))

    visit(root, Base(), "", 0)
    for m in re.finditer(r"\bbind(?:AndHandle|Flow)?\(\s*(?:(?:new\s+)?([A-Z]\w*)(?:\([^()\n]*\))?\.)?(\w+)", text):
        scope = next((s.name for s in reversed(out.symbols) if s.kind in ("object", "class") and s.start_line <= line_at(m.start()) <= s.end_line), "")
        r.mount(Base(), f"type:{m[1]}.{m[2]}" if m[1] else f"own:{scope}.{m[2]}" if scope else f"own:{m[2]}", line_at(m.start()))
    r.close()


def _scala(out: ParsedFile, src: bytes, root: object) -> None:
    if b"http4s" in src:
        _http4s(out, root)
    if b"akka.http" in src or b"pekko.http" in src:
        _akka(out, src, root)


_PLAY = re.compile(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[ \t]+(/\S*)[ \t]+@?([\w.]+)(?:\s*\(.*)?$")


def play_routes(out: ParsedFile, text: str, whole: bool = True) -> None:
    """``conf/routes`` of a Play application. ``whole`` is false for a file that another one includes, such as ``conf/api.routes``."""
    for i, raw in enumerate(text.splitlines()[:20_000], 1):
        if m := _PLAY.match(raw.strip()[:1000]):
            path = re.sub(r"\$(\w+)<[^>]*>", r"{\1}", re.sub(r"[:*](\w+)", r"{\1}", m[2]))
            out.endpoints.append(EndpointRef(m[1], path, i, m[3], "Play", "" if whole else "included", needs_mount=not whole))
            if len(out.endpoints) >= MAX_ROUTES:
                break


# ---- Rust: Diesel ---------------------------------------------------------------------------------------------
def _rust(out: ParsedFile, src: bytes, root: object) -> None:
    if b"diesel" not in src and b"table!" not in src:
        return
    text = without_comments(src, root)
    lines, line_at = text.split("\n"), lines_in(text)
    for m in re.finditer(r"\btable!\s*\{\s*(?:use\s[^;{}]{1,200};\s*|#\[[^\]\n]*\]\s*)*(?:\w+\.)?(\w+)\s*\(", text):
        first = line_at(m.start(1))
        end = next((k for k in range(line_at(m.start()), min(len(lines), first + 400) + 1) if k > first and lines[k - 1].startswith("}")), first)
        body = "\n".join(lines[first - 1: end])[:40_000]
        out.symbols.append(Symbol(m[1], "table", line_at(m.start()), end, signature=f"table! {{ {m[1]} }}", name_line=first, exported=True,
                                  meta={"model": True, "table": m[1], "fields": [{"name": a, "type": b} for a, b in re.findall(r"\b(\w+)\s*->\s*(\w+(?:<\w+>)?)", body)][:60], "refs": []}))
    tables = {s.name: s for s in out.symbols if s.kind == "table"}
    for a, b in re.findall(r"\bjoinable!\(\s*(\w+)\s*->\s*(\w+)\s*\(", text):
        if a in tables and b != a:
            tables[a].meta["refs"].append(b)
    rows = []
    for i, ln in enumerate(lines, 1):
        ln = ln[:1000]
        if "::table" in ln or "table_name" in ln or "insert_into" in ln:
            wrote = re.search(r"\b(?:insert_into|update|delete|replace_into)\(\s*(?:\w+::)*?(\w+)(?:::table)?\b", ln)
            named = re.search(r"\btable_name\s*=\s*\"?(?:\w+::)*(\w+)", ln)
            names = {x: "reads" for x in re.findall(r"\b(\w+)::table\b", ln)} | ({wrote[1]: "writes"} if wrote else {})
            rows += [[x, how, i] for x, how in names.items()] + ([[named[1], "stored in", i]] if named else [])
    if rows:
        out.wires.append({"kind": "tables", "line": rows[0][2], "rows": rows[:MAX_ROUTES]})


# ---- C++: GoogleTest, Catch2, Qt, Crow and Drogon -----------------------------------------------------------------
_GTEST = {"TEST", "TEST_F", "TEST_P", "TYPED_TEST", "TYPED_TEST_P"}
_CATCH = {"TEST_CASE", "SCENARIO", "TEST_CASE_METHOD", "TEMPLATE_TEST_CASE", "TEST_CASE_FIXTURE"}


def _cpp(out: ParsedFile, src: bytes, root: object) -> None:
    if b"TEST" in src or b"SCENARIO" in src:
        _cpp_tests(out, root)
    if b"connect(" in src and (b"SIGNAL(" in src or b"&" in src):
        _qt(out, root)
    if b"CROW_" in src or b"ADD_METHOD_TO" in src or b"METHOD_ADD" in src or b"PATH_ADD" in src:
        _cpp_routes(out, without_comments(src, root))


def _cpp_tests(out: ParsedFile, root: object) -> None:
    for s in out.symbols:
        if s.kind == "function" and s.name in _GTEST and len(s.params) == 2:
            s.meta = {"callback": "test"} | ({"owner": s.params[0]} if s.name in ("TEST_F", "TEST_P") else {})
            s.name, s.params = f"{s.params[0]}.{s.params[1]}"[:120], []
    if not any(c.name in _CATCH for c in out.calls):
        return
    loose = sorted((c for c in out.calls if c.caller is None), key=lambda c: c.line)
    at = [c.line for c in loose]
    for n in walk(root):  # TEST_CASE("adds") { ... } reads as a call and a block after it
        if n.type != "expression_statement" or (call := child(n, "call_expression")) is None or (name := text_of(call.child_by_field_name("function"))[:40]) not in _CATCH:
            continue
        block, title = n.next_named_sibling, re.search(r"\"((?:\\.|[^\"\\\n]){1,200})\"", text_of(call)[:600])
        if block is None or block.type != "compound_statement" or title is None or len(out.symbols) > 20_000:
            continue
        first, last = line_of(n), block.end_point[0] + 1
        out.symbols.append(Symbol(title[1][:120], "function", first, last, signature=re.sub(r"\s+", " ", text_of(call)[:200]), name_line=first, meta={"callback": "test"}))
        for c in loose[bisect.bisect_left(at, first): bisect.bisect_right(at, last)]:
            if c.caller is None and c.name != name:
                c.caller = len(out.symbols) - 1


def _qt(out: ParsedFile, root: object) -> None:
    rows = []
    for n in walk(root):
        if n.type != "call_expression" or (called := n.child_by_field_name("function")) is None or text_of(called)[-7:] != "connect" or (box := n.child_by_field_name("arguments")) is None:
            continue
        items, line = [c for c in box.named_children if c.type != "comment"], line_of(n)
        plain = [re.sub(r"\s", "", text_of(x)[:200]) for x in items[:6]]
        old = [m[1] if (m := re.match(r"(?:SIGNAL|SLOT)\((\w+)\(", x)) else "" for x in plain]
        new = [m[1] if (m := re.fullmatch(r"&((?:\w+::)*\w+)", x) or re.fullmatch(r"(?:qOverload|QOverload)<.*>(?:::of)?\(&((?:\w+::)*\w+)\)", x)) else "" for x in plain]
        if len(items) >= 3 and new[1]:
            slot = next((x for x in new[2:4] if x), "")
            inline = any(x.type == "lambda_expression" for x in items[2:4])
            if slot or inline:
                rows.append([new[1], slot, line])
        elif len(items) >= 4 and old[1] and old[3]:
            rows.append([old[1], old[3] if plain[2] == "this" else f"?::{old[3]}", line])
        elif len(items) == 3 and old[1] and old[2]:
            rows.append([old[1], old[2], line])
    if rows:
        out.wires.append({"kind": "slots", "line": rows[0][2], "rows": rows[:MAX_ROUTES]})


def _cpp_routes(out: ParsedFile, text: str) -> None:
    typed = lambda path: re.sub(r"<(\w+)>", r"{\1}", path)  # noqa: E731
    crow, line_at = Routes(out, "Crow"), lines_in(text)
    prints = {m[1]: m[2] for m in re.finditer(r"\bBlueprint\s+(\w+)\s*[({]\s*\"([^\"\n]*)\"", text)}
    for m in re.finditer(r"\bCROW_(BP_)?ROUTE\(\s*([\w.>-]{1,80})\s*,\s*(\"[^\"\n]*\"|[^)\n]{1,200})\)", text):
        after = text[m.end(): m.end() + 300]
        named = re.match(r"\s*\.\s*methods?\(([^\n]{0,200}?)\)\s*(?:\(|\.|;|\n|$)", after)
        methods = [x.upper() for x in re.findall(r"\"(\w+)\"_method|HTTPMethod::(\w+)", named[1]) for x in x if x] if named else ["GET"]
        path = typed(m[3].strip('"')) if m[3][0] == '"' else None
        base = Base().then([prints.get(m[2]), path]) if m[1] else Base().then([path])
        for method in dict.fromkeys(methods or ["ANY"]):
            crow.add(base, method, line_at(m.start()))
    drogon = Routes(out, "Drogon")
    for m in re.finditer(r"\b(ADD_METHOD_TO|METHOD_ADD|PATH_ADD)\(\s*(?:([\w:]+)\s*,\s*)?\"([^\"\n]*)\"((?:\s*,\s*[^,)\n]{1,120})*)\)", text):
        methods = [x.upper() for x in re.findall(r",\s*(?:drogon::)?(Get|Post|Put|Patch|Delete|Head|Options)\b", m[4])] or ["ANY"]
        path = re.sub(r"\{(?:\d+:)?(\w+)\}", r"{\1}", m[3].split("?")[0])
        line = line_at(m.start())
        for method in dict.fromkeys(methods):  # METHOD_ADD puts the names of the namespace and the class in front
            drogon.add(Base(unsure=m[1] == "METHOD_ADD").then([path]), method, line, m[2].replace("::", ".") if m[2] else "")


# ---- R: plumber and Shiny ---------------------------------------------------------------------------------------------
def _r(out: ParsedFile, src: bytes, root: object) -> None:
    if b"@get" in src or b"@post" in src or b"@put" in src or b"@delete" in src or b"@patch" in src or b"pr_" in src:
        _plumber(out, root)
    if b"input$" in src or b"output$" in src or b"Input(" in src or b"Output(" in src:
        _shiny(out, root)


def _plumber(out: ParsedFile, root: object) -> None:
    r = Routes(out, "plumber")
    at = {s.start_line: i for i, s in enumerate(out.symbols) if s.kind == "function"}
    found: list[tuple[str, str]] = []
    path = lambda raw: re.sub(r"<(\w+)(?::[^<>]*)?>", r"{\1}", raw)  # noqa: E731
    for n in root.named_children:
        if n.type == "comment":
            if m := re.match(r"#['*]\s*@(get|post|put|patch|delete|head|options)\s+(\S+)", text_of(n)[:300]):
                found.append((m[1].upper(), path(m[2])))
            continue
        idx = at.get(line_of(n))
        if found and (n.type == "function_definition" or idx is not None):
            for method, where in found:
                r.add(Base().then([where]), method, line_of(n), out.symbols[idx].name if idx is not None else "", idx)
        found = []
    for n in walk(root):
        if n.type == "call" and (m := re.fullmatch(r"(?:plumber::)?pr_(get|post|put|patch|delete|head)", text_of(n.child_by_field_name("function"))[:40])):
            items = [a.child_by_field_name("value") for a in n.child_by_field_name("arguments").named_children if a.type == "argument"]
            texts = [x for x in items if x is not None and x.type == "string"]
            last = text_of(items[-1])[:120] if items and items[-1] is not None else ""
            r.add(Base().then([path(text_of(texts[0]).strip("\"'")) if texts else None]), m[1].upper(), line_of(n), last if re.fullmatch(r"[\w.]+", last) else "")
    r.close()


def _shiny(out: ParsedFile, root: object) -> None:
    """The controls and outputs of a page, and the code on the server that reads and fills them."""
    rows, count = [], 0

    def give(name: str, n) -> None:  # noqa: ANN001
        nonlocal count
        if count < 400:
            count += 1
            out.symbols.append(Symbol(name[:120], "element", line_of(n), n.end_point[0] + 1, signature=re.sub(r"\s+", " ", text_of(n)[:200])[:120], name_line=line_of(n)))

    for n in walk(root):
        if n.type == "call" and (m := re.fullmatch(r"(?:\w+::)?(\w+)(Input|Output|Button|Link|Buttons)", text_of(n.child_by_field_name("function"))[:60])) and not re.match(r"update", m[1]):
            first = next((a for a in n.child_by_field_name("arguments").named_children if a.type == "argument"), None)
            name = re.fullmatch(r"(?:\w*[iI]d\s*=\s*)?(?:ns\(\s*)?[\"']([\w.\-]+)[\"']\s*\)?", text_of(first)[:120]) if first is not None else None
            if name and m[2] == "Output":
                rows.append([f"output${name[1]}", line_of(n)])
            elif name:
                give(f"input${name[1]}", n)
        elif n.type == "extract_operator" and text_of(n.child_by_field_name("lhs")) == "input" and text_of(n)[5:6] == "$":
            rows.append([f"input${text_of(n.child_by_field_name('rhs'))[:80]}", line_of(n)])
        elif n.type == "binary_operator" and (left := n.child_by_field_name("lhs")) is not None and left.type == "extract_operator" and re.fullmatch(r"output\$[\w.]+", text_of(left)[:100]):
            give(text_of(left), n)
    if rows:
        out.wires.append({"kind": "shiny", "line": rows[0][1], "rows": rows[:MAX_ROUTES]})


# ---- Lua: Lapis --------------------------------------------------------------------------------------------------------
def _lua(out: ParsedFile, src: bytes, root: object) -> None:
    if b"lapis" not in src:
        return
    apps = set(re.findall(r"\b(\w+)\s*=\s*(?:lapis|require\(?\s*[\"']lapis[\"']\s*\)?)\.Application\(", without_comments(src, root)))
    r = Routes(out, "Lapis")
    for n in walk(root):
        called = n.child_by_field_name("name") if n.type == "function_call" else None
        if called is None or called.type != "method_index_expression" or text_of(called.child_by_field_name("table"))[:60] not in apps:
            continue
        name, items = text_of(called.child_by_field_name("method")), [c for c in n.child_by_field_name("arguments").named_children if c.type != "comment"]
        if name not in VERBS | {"match"} or not items:
            continue
        said = [text_of(child(x, "string_content")) for x in items if x.type == "string"]
        path, last = next((x for x in said if x.startswith("/")), None), items[-1]
        methods = [name.upper()] if name != "match" else ["ANY"]
        if name == "match" and last.type == "function_call" and text_of(last.child_by_field_name("name")) == "respond_to":
            methods = [k for k in re.findall(r"(?:^|[{,;\n])\s*([A-Z]+)\s*=", text_of(last)[:20_000]) if k.lower() in VERBS] or methods
        handler = text_of(last)[:100] if last.type in ("identifier", "dot_index_expression") else ""
        for m in dict.fromkeys(methods):
            r.add(Base().then([re.sub(r":(\w+)(?:\[[^\]]*\])?", r"{\1}", path.replace("*", "{rest}")) if path is not None else None]), m, line_of(n), handler)
    r.close()


# ---- scripts ------------------------------------------------------------------------------------------------------------
def _powershell(out: ParsedFile, src: bytes, root: object) -> None:
    """``Export-ModuleMember`` names what a module gives away."""
    named = [x for m in re.finditer(rb"^[ \t]*Export-ModuleMember\s+(?:-Function\s+)?([^\r\n]{1,2000})", src, re.M | re.I) for x in re.findall(r"[\w*-]+", m[1].decode("utf-8", "replace"))]
    if named and "*" not in named:
        for s in out.symbols:
            if s.kind == "function":
                s.exported = s.name in named


FINISH: dict[str, Callable[[ParsedFile, bytes, object], None]] = {
    "kotlin": _kotlin, "swift": _swift, "dart": _dart, "scala": _scala, "rust": _rust, "cpp": _cpp, "r": _r, "lua": _lua, "powershell": _powershell,
}


def finish(out: ParsedFile, src: bytes, root: object) -> None:
    """Called once for each parsed file, when its symbols and calls are known."""
    if step := FINISH.get(out.language):
        step(out, src, root)


# ---- all files --------------------------------------------------------------------------------------------------------------
def router_of(k: Linker, path: str, target: str) -> tuple[str, str] | None:
    """(file, router) that a mount means: ``type:Orders``, ``type:Orders.routes``, ``own:Shop.routes`` or ``fn:orders``."""
    how, _, name = target.partition(":")
    if how == "own":
        return path, name
    if how == "fn":
        found = k.resolve_call(path, CallRef(name, 0))
        return (found[0][0], f"fn {k.sym(found[0]).name}") if found else None
    name, _, member = name.partition(".")
    hit = k._type_named(path, name)
    return (hit[0][0], f"{k.sym(hit[0]).name}.{member}" if member else f"type {k.sym(hit[0]).name}") if hit else None


def play_handler(k: Linker, handler: str) -> Found | None:
    """``controllers.OrderController.show`` in a routes file."""
    owner, _, name = handler.rpartition(".")
    hits = k.fqn.get(owner, ())
    found = k.member(hits[0], name) if len(hits) == 1 else None
    return (found[0], 1.0, "named in the routes file") if found else None


def link_frameworks(k: Linker) -> None:
    _screens(k)
    wires: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for path, pf in k.files.items():
        for w in pf.wires:
            if w["kind"] in ("tables", "slots", "shiny"):
                wires[w["kind"]].append((path, w))
    add = lambda *a: k.out.edges.append(Edge(*a))  # noqa: E731
    tables: dict[str, list[SymRef]] = defaultdict(list)
    for path, pf in k.files.items() if wires["tables"] else ():
        for i, s in enumerate(pf.symbols):
            if s.kind == "table" and pf.language == "rust":
                tables[s.name].append((path, i))
    for path, w in wires["tables"]:
        for name, how, line in w["rows"]:
            found = tables.get(name, ())
            hits = [r for r in found if k.same_program(r[0], path)] if len(found) <= 50 else []
            around = k._around(path, line)
            if len(hits) == 1 and how == "stored in":
                near = next((i for i, s in enumerate(k.files[path].symbols) if s.kind in ("struct", "enum") and line <= s.name_line <= line + 8), None)
                add("references", path, hits[0][0], None if near is None else (path, near), hits[0], line, 0.95, "table named in an attribute", "stored in")
            elif len(hits) == 1 and around is not None:
                add("queries", path, hits[0][0], (path, around), hits[0], line, 0.95, "table of a Diesel query", how)
    for path, w in wires["slots"]:
        for row in w["rows"]:
            _slot(k, path, *row, add)
    for path, w in wires["shiny"]:
        _shown(k, path, w["rows"], add)


def _slot(k: Linker, path: str, signal: str, slot: str, line: int, add: Callable) -> None:
    """``handles`` from a slot to the signal that starts it."""
    around = k._around(path, line)
    here = None if around is None else (path, around)
    to = _cpp_member(k, path, signal, here)
    if not slot:  # a function written in place belongs to the function that connects it
        src, sure = here, 0.8
    elif slot.startswith("?::"):
        src, sure = _only_slot(k, slot[3:]), 0.8
    else:
        src, sure = _cpp_member(k, path, slot, here), 0.95 if "::" in slot else 0.9
    if src is not None and src != to:
        add("handles", src[0], to[0] if to else src[0], src, to, line if src[0] == path else k.sym(src).start_line, sure, "connected to this signal" if src[0] == path else f"connected in {posixpath.basename(path)}, line {line}", signal)


def _cpp_member(k: Linker, path: str, name: str, near: SymRef | None) -> SymRef | None:
    owner, _, last = name.rpartition("::")
    home = None
    if owner:
        hit = k._type_named(path, owner.rsplit("::", 1)[-1])
        home = hit[0] if hit else None
    elif near is not None:
        home = k.enclosing_type(*near)
    found = k.member(home, last) if home else None
    return k._body_of(found[0]) if found else None


def _only_slot(k: Linker, name: str) -> SymRef | None:
    hits = [r for r in k.names.get(("c", name), ()) if k.files[r[0]].symbols[r[1]].kind in FUNCTION_KINDS]
    bodies = {k._body_of(r) for r in hits[:20]}
    return bodies.pop() if len(bodies) == 1 else None


def _shown(k: Linker, path: str, rows: list, add: Callable) -> None:
    """``input$n`` to the control that gives it, in the same file or the other half of the same application."""
    folder = posixpath.dirname(path)
    other = [p for p in k.by_dir.get(folder, ()) if p != path and re.fullmatch(r"(?:ui|server|global|app)\.[rR]", posixpath.basename(p))] if re.fullmatch(r"(?:ui|server)\.[rR]", posixpath.basename(path)) else []
    where: dict[str, list[SymRef]] = defaultdict(list)
    for p in (path, *other):
        for i, s in enumerate(k.files[p].symbols):
            if s.kind == "element":
                where[s.name].append((p, i))
    seen = set()
    for name, line in rows:
        hits = [r for r in where.get(name, ()) if r[0] == path] or where.get(name, ())
        if len(hits) != 1 or (name, line) in seen:
            continue
        seen.add((name, line))
        around = [i for i, s in enumerate(k.files[path].symbols) if s.start_line <= line <= s.end_line and (path, i) != hits[0]]
        src = (path, max(around, key=lambda i: k.files[path].symbols[i].start_line)) if around else None
        add("references", path, hits[0][0], src, hits[0], line, 1.0 if hits[0][0] == path else 0.95, "same Shiny application", "shows" if name.startswith("output$") else "reads")


def _screens(k: Linker) -> None:
    """A widget or view that makes another one shows it: ``renders`` in place of ``calls``."""
    if not any(pf.language in ("swift", "dart") for pf in k.code.values()):
        return
    known: dict[SymRef, bool] = {}

    def shown(ref: SymRef | None) -> bool:
        if ref is None:
            return False
        if ref not in known:
            language = k.files[ref[0]].language
            word = re.compile(r"(?:^|\.)View$" if language == "swift" else r"Widget$")
            known[ref] = any(word.search(b) for r in k._lineage(ref) for b in k.files[r[0]].symbols[r[1]].bases)
        return known[ref]

    def screen(ref: SymRef | None) -> bool:
        return shown(ref) or ref is not None and "State" in k.files[ref[0]].symbols[ref[1]].bases  # the state of a widget builds it

    def holder(ref: SymRef | None) -> SymRef | None:
        symbols = k.files[ref[0]].symbols if ref else []
        at = ref[1] if ref else None
        while at is not None and symbols[at].kind in FUNCTION_KINDS:
            at = symbols[at].parent
        return (ref[0], at) if at is not None else None

    for n, e in enumerate(k.out.edges):
        if e.kind != "calls" or not e.dst_symbol or k.files[e.src_file].language not in ("swift", "dart"):
            continue
        target = e.dst_symbol
        s = k.files[target[0]].symbols[target[1]]
        if s.kind in FUNCTION_KINDS and s.kind != "constructor" or s.kind == "constructor" and s.parent is None:
            continue
        target = (target[0], s.parent) if s.kind == "constructor" else target
        makes = e.src_symbol is not None and re.search(r"\bWidget\b", k.files[e.src_file].symbols[e.src_symbol[1]].signature.split("(")[0]) is not None
        if shown(target) and (makes or screen(holder(e.src_symbol))) and holder(e.src_symbol) != target:
            k.out.edges[n] = replace(e, kind="renders", dst_symbol=target, label=k.files[target[0]].symbols[target[1]].name)
            k._merged.add(e.src_file)

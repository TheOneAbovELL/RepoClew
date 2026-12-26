"""Routes of Actix, Axum and Rocket, which are values that functions build up and hand to each other.

Each function that builds a router becomes a router of its own, called ``fn name``; where one function takes the router
of another, that is a mount. The linker then puts the addresses together, also across files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import EndpointRef, ParsedFile

_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
_BUILDS = re.compile(r"\b(?:App::new|Router::new|web::scope|web::resource|scope|rocket::build|rocket::custom|ServiceConfig|Router::with_\w+)\b")
_MACRO = re.compile(r"^#\[\s*(?:\w+::)*(get|post|put|patch|delete|head|options|route)\(\s*\"([^\"]*)\"(.*)\)\s*\]$", re.S)
_ANY_MACRO = re.compile(r"#\[\s*(?:\w+::)*(?:get|post|put|patch|delete|head|options|route)\(\s*\"")
_NAME = re.compile(r"(?:\w+::)*\w+")
MAX_NODES = 60_000


@dataclass
class Router:
    routes: list[tuple] = field(default_factory=list)  # method, path, handler, line, what runs before it as (name, line)
    uses: list[tuple] = field(default_factory=list)    # prefix, router of another function, line, what runs before it
    wraps: list[tuple[str, int]] = field(default_factory=list)  # Actix: before everything in this scope, wherever it is written
    prefix: str = ""      # of a scope or a resource
    methods: list[tuple[str, str]] = field(default_factory=list)  # get(show).post(add), waiting for a path
    framework: str = ""


def _text(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None else ""


def _literal(n) -> str | None:  # noqa: ANN001
    m = re.fullmatch(r"r?#*\"([^\"]*)\"#*", _text(n)[:400])
    return m[1] if m else None


def _join(*parts: str) -> str:
    return "/" + "/".join(p.strip("/") for p in parts if p.strip("/"))


def _close(made: Router) -> None:
    """Put what a scope wraps around itself in front of everything in it. The first ``wrap`` stands nearest to the handler."""
    if made.wraps:
        wraps, made.wraps = tuple(made.wraps), []
        made.routes = [(*r[:4], (*wraps, *r[4])) for r in made.routes]
        made.uses = [(*u[:3], (*wraps, *u[3])) for u in made.uses]


def find(out: ParsedFile, src: bytes, root) -> None:  # noqa: ANN001
    whole = src.decode("utf-8", "replace")
    if _BUILDS.search(whole):
        _Reader(out).functions(root)
    if _ANY_MACRO.search(whole):
        _macros(out, root, "Rocket" if re.search(r"\brocket\b|routes!\[", whole) else "Actix")


def _macros(out: ParsedFile, root, framework: str) -> None:  # noqa: ANN001
    """``#[get("/x")] async fn show()``: the address counts from where the function is mounted by its name."""
    stack, budget = [root], MAX_NODES
    by_line = {s.name_line: i for i, s in enumerate(out.symbols) if s.kind in ("function", "method")}
    while stack and (budget := budget - 1) > 0:
        found = []
        for c in stack.pop().named_children:
            if c.type == "attribute_item":
                found += [m] if (m := _MACRO.match(_text(c)[:600])) else []
                continue
            if c.type == "function_item" and (name := c.child_by_field_name("name")) is not None and (idx := by_line.get(name.start_point[0] + 1)) is not None:
                for m in found:
                    named = [x.upper() for x in re.findall(r"\bmethod\s*=\s*\"(\w+)\"", m[3])]
                    for method in named or ["ANY" if m[1] == "route" else m[1].upper()]:
                        path = re.sub(r"<(\w+)\.\.>", r"<\1>", m[2].split("?")[0])
                        out.endpoints.append(EndpointRef(method, path, name.start_point[0] + 1, _text(name), framework, f"fn {_text(name)}", idx, needs_mount=True))
            elif c.type in ("mod_item", "declaration_list", "impl_item"):
                stack.append(c)
            if c.type not in ("line_comment", "block_comment"):
                found = []


class _Reader:
    def __init__(self, out: ParsedFile):
        self.out, self.budget = out, MAX_NODES
        self.known: dict[str, Router] = {}  # variables of the function at hand
        self.used: set[str] = set()

    def functions(self, root) -> None:  # noqa: ANN001
        stack = [root]
        while stack:
            n = stack.pop()
            if n.type == "function_item":
                body = n.child_by_field_name("body")
                if body is not None and _BUILDS.search(_text(n)[:200_000]):
                    self.one(n, body)
            elif n.type in ("source_file", "mod_item", "declaration_list", "impl_item"):
                stack.extend(n.named_children)

    def one(self, fn, body) -> None:  # noqa: ANN001
        name = f"fn {_text(fn.child_by_field_name('name'))}"
        given = re.search(r"\b(\w+)\s*:\s*&\s*mut\s+(?:\w+::)*ServiceConfig\b", _text(fn.child_by_field_name("parameters")))
        self.known, self.used, whole = {given[1]: Router(framework="Actix")} if given else {}, set(), Router()

        def take(made: Router) -> None:
            _close(made)
            whole.routes += [r for r in made.routes if r not in whole.routes]
            whole.uses += [u for u in made.uses if u not in whole.uses]
            whole.framework = whole.framework or made.framework

        def visit(n, depth: int = 0) -> None:  # noqa: ANN001
            self.budget -= 1
            if self.budget < 0 or n.type == "function_item" or depth > 150:
                return
            target, value = n.child_by_field_name("pattern") or n.child_by_field_name("left"), n.child_by_field_name("value") or n.child_by_field_name("right")
            if n.type in ("let_declaration", "assignment_expression") and value is not None and (made := self.read(value)):
                self.known[_text(target).removeprefix("mut ").strip()] = made
                return
            if n.type == "call_expression" and (made := self.read(n)):
                if not any(made is k for k in self.known.values()):  # cfg.service(...) changes cfg itself
                    take(made)
                return
            for c in n.named_children:
                visit(c, depth + 1)

        visit(body)
        for var, made in self.known.items():  # let app = Router::new()...; axum::serve(listener, app)
            if var not in self.used:
                take(made)
        for method, path, handler, line, guards in whole.routes[:400]:
            for guard, at in guards:
                self.out.wires.append({"kind": "guard", "line": at, "at": line, "names": [guard], "scope": "route", "how": "middleware", "handler": handler})
            self.out.endpoints.append(EndpointRef(method, path, line, handler, whole.framework or "Axum", name, None, needs_mount=bool(given)))
        for prefix, target, line, guards in whole.uses[:200]:
            for guard, at in guards:
                self.out.wires.append({"kind": "guard", "line": at, "at": line, "names": [guard], "scope": "mount", "how": "middleware"})
            self.out.mounts.append({"target": target, "prefix": prefix, "line": line, "on": name, "replaces": False})

    def read(self, n, depth: int = 0) -> Router | None:  # noqa: ANN001
        """What an expression builds, or None when it has nothing to do with routes."""
        while n is not None and n.type in ("await_expression", "try_expression", "parenthesized_expression", "reference_expression") and n.named_children:
            n = n.named_children[0]
        if n is None or depth > 120:
            return None
        if n.type == "identifier":
            made = self.known.get(_text(n))
            if made and depth:
                self.used.add(_text(n))
            return made
        fn = n.child_by_field_name("function") if n.type == "call_expression" else None
        if fn is None:
            return None
        args, line = [a for a in n.child_by_field_name("arguments").named_children if "comment" not in a.type], fn.end_point[0] + 1
        if fn.type != "field_expression":
            return self.start(re.sub(r"::<.*?>$", "", _text(fn)[:200]), args)
        value = fn.child_by_field_name("value")
        base = self.known.get(_text(value)) if value.type == "identifier" else self.read(value, depth + 1)
        return self.step(base, _text(fn.child_by_field_name("field")), args, line, depth) if base is not None else None

    def start(self, name: str, args: list) -> Router | None:
        last, first = name.rsplit("::", 1)[-1], _literal(args[0]) if args else None
        if re.search(r"(?:^|::)App::new$", name):
            return Router(framework="Actix")
        if re.search(r"(?:^|::)Router::(?:new|with_\w+)$", name):
            return Router(framework="Axum")
        if re.search(r"(?:^|::)rocket::(?:build|custom|ignite)$|^Rocket::build$", name):
            return Router(framework="Rocket")
        if name in ("scope", "resource") or re.search(r"(?:^|::)web::(?:scope|resource)$", name):
            return Router(prefix=first, framework="Actix") if first is not None else None
        if last in _VERBS | {"any", "method"} and not args and re.search(r"(?:^|::)web::\w+$", name):
            return Router(methods=[("ANY" if last in ("any", "method") else last.upper(), "")], framework="Actix")
        if last in _VERBS | {"any"} and args and (name == last or "routing::" in name):
            return Router(methods=[("ANY" if last == "any" else last.upper(), self.handler(args[0]))], framework="Axum")
        return None

    @staticmethod
    def handler(n) -> str:  # noqa: ANN001
        raw = re.sub(r"::<.*?>$", "", _text(n)[:200])
        return raw if _NAME.fullmatch(raw) else ""

    def step(self, base: Router, method: str, args: list, line: int, depth: int) -> Router:
        first = _literal(args[0]) if args else None
        if base.methods:  # still waiting for a path
            if method in _VERBS and args:
                base.methods.append((method.upper(), self.handler(args[0])))
            elif method in ("to", "to_async") and args:
                base.methods[-1] = (base.methods[-1][0], self.handler(args[0]))
            return base
        if method in ("wrap", "layer", "route_layer") and args:
            if name := self.guard(args[0]):
                if base.framework == "Axum":  # it stands before what was added so far; the last one runs first
                    base.routes = [(*r[:4], ((name, line), *r[4])) for r in base.routes]
                    base.uses = [(*u[:3], ((name, line), *u[3])) if method == "layer" or u[3] is not None else u for u in base.uses]
                else:
                    base.wraps.insert(0, (name, line))
            return base
        got = self.read(args[-1], depth + 1) if args and method in ("route", "nest", "mount", "service", "merge", "configure") else None
        if method == "route" and len(args) == 2 and first is not None:
            base.routes += [(verb, _join(base.prefix, first), handler, line, ()) for verb, handler in (got.methods if got else [("ANY", "")])]
        elif method == "route" and len(args) == 1 and got:
            base.routes += [(verb, _join(base.prefix), handler, line, ()) for verb, handler in got.methods]
        elif method in ("to", "to_async") and args and base.prefix:
            base.routes.append(("ANY", _join(base.prefix), self.handler(args[0]), line, ()))
        elif method in ("nest", "mount") and len(args) == 2 and first is not None:
            self.take(base, _join(base.prefix, first), args[1], got, line)
        elif method in ("service", "merge", "configure") and args:
            self.take(base, base.prefix, args[-1], got, line)
        return base

    @staticmethod
    def take(base: Router, prefix: str, arg, got: Router | None, line: int) -> None:  # noqa: ANN001
        if got is not None:
            _close(got)
            base.routes += [(verb, _join(prefix, path), handler, at, guards) for verb, path, handler, at, guards in got.routes]
            base.uses += [(_join(prefix, more), target, at, guards) for more, target, at, guards in got.uses]
            return
        raw, guards = _text(arg)[:4000], []
        while m := re.search(r"\.\s*(?:layer|route_layer|wrap)\((.*)\)\s*$", raw, re.S):  # users().layer(from_fn(auth))
            head = raw[: raw.index(m[0])]
            if name := _Reader.named(m[1]):
                guards.append((name, line))
            raw = head.strip()
        names = []
        if m := re.match(r"^(?:\w+::)*\w*(?:routes|services)!\s*[\[(](.*)[\])]$", raw, re.S):
            names = [x.strip() for x in m[1].split(",")]
        elif m := re.match(r"^((?:\w+::)*\w+)(?:\([^()]*\))?$", raw):
            names = [m[1]]
        base.uses += [(prefix, x, line, tuple(guards)) for x in names if _NAME.fullmatch(x)]

    def guard(self, n) -> str:  # noqa: ANN001
        return self.named(_text(n)[:400])

    @staticmethod
    def named(raw: str) -> str:
        """``from_fn(auth)`` -> auth, ``from_fn_with_state(state, auth)`` -> auth, ``Logger::default()`` -> Logger."""
        if m := re.match(r"^(?:\w+::)*(?:from_fn|from_fn_with_state|map_request|mw_from_fn)\((?:.*,)?\s*((?:\w+::)*\w+)\s*\)", raw.strip(), re.S):
            return m[1]
        m = re.match(r"^((?:\w+::)*?)([A-Z]\w*)(?:::\w+)?\b", raw.strip()) or re.match(r"^((?:\w+::)*)(\w+)\s*(?:\(|$)", raw.strip())
        return m[1] + m[2] if m else ""

"""Pages of web interfaces: addresses in a router's list, in ``<Route>`` elements or in the names of files, and the
components that a template shows by a name it does not import.

``finish`` runs while one JavaScript or TypeScript file is read. ``by_place`` and ``link`` run when all files are known.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from typing import TYPE_CHECKING

from .model import CallRef, Edge, EndpointRef, ParsedFile

if TYPE_CHECKING:
    from .linking import Linker, SymRef

MAX_NODES = 60_000
MAX_DEPTH = 60
VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE")
_SHOWS = ("component", "Component", "element", "loadComponent", "lazy", "render")
_LIST = re.compile(r"\bpath\b\s*:")
_TABLE = re.compile(r"\b(?:component|Component|element|loadComponent|loadChildren|lazy)\b\s*[:(]")
_IMPORT = re.compile(r"\bimport\(\s*(?:/\*.*?\*/\s*)?[\"'`]([^\"'`$]+)[\"'`]\s*,?\s*\)", re.S)
_PICKED = re.compile(r"\.then\(\s*\(?\s*(?:\{\s*(\w+)[^{}]*\}|(\w+))\s*\)?\s*=>\s*(?:\(\{\s*\w+\s*:\s*)?(?:\w+\.)?(\w+)")
_KEEPS_OUT = re.compile(r"auth|require|protect|private|guard|login|permission|role|admin", re.I)
_CUSTOM = re.compile(r"<([a-z][\w]*(?:-[\w]+)+)\b")


def _say(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def _text_of(n) -> str | None:  # noqa: ANN001
    m = re.fullmatch(r"[\"'`]([^\"'`$]*)[\"'`]", _say(n)[:300]) if n is not None else None
    return m[1] if m else None


def address(raw: str) -> str:
    """``/user/:id(\\d+)?`` as ``/user/{id}``, also where the name does not begin a step, as in ``/@:user``."""
    return re.sub(r":(\w+)(?:\([^()]*\))?[?*+]?", r"{\1}", raw)


def _below(prefix: str, path: str) -> str:
    return path if path.startswith("/") else f"{prefix.rstrip('/')}/{path}".rstrip("/") if path else prefix


def _component(n) -> tuple[str, list[str]]:  # noqa: ANN001
    """(what is shown: a name, or ``import:./file#Name``; what stands around it and can keep people out)."""
    whole = _say(n)[:4000]
    if m := _IMPORT.search(whole):
        picked = _PICKED.search(whole, m.end())
        return f"import:{m[1]}" + (f"#{picked[3]}" if picked and picked[3] != "default" else ""), []
    if re.fullmatch(r"[\w$]+", whole):
        return whole, []
    names = [x for x in re.findall(r"<([A-Z][\w.]*)", whole) if not re.search(r"(?:^|\.)(?:Suspense|Fragment|React\w*|ErrorBoundary)$", x)]
    around = [x for x in names[:-1] if _KEEPS_OUT.search(x)]
    return next((x for x in names if x not in around), ""), around


class _Reader:
    def __init__(self, out: ParsedFile, decoded: str):
        self.out, self.left = out, MAX_NODES
        from_ = " ".join(i.module for i in out.imports)
        self.framework = "Angular page" if "@angular/" in from_ else "Vue Router page" if "vue" in from_ and "react" not in from_ else "React Router page" if "react" in from_ else ""
        self.elements = "<Route" in decoded or "Route " in decoded or "Screen" in decoded

    def _add(self, path: str, line: int, handler: str, guards: list[str], router: str) -> None:
        if "*" in path or len(self.out.endpoints) > 3000:  # what is shown when nothing else fits has no address
            return
        fw = self.framework or ("Vue Router page" if handler.startswith("import:") or self.out.language not in ("tsx", "jsx") else "React Router page")
        self.out.endpoints.append(EndpointRef("GET", address(path) or "/", line, handler, fw, router))
        if guards:
            self.out.wires.append({"kind": "guard", "line": line, "names": guards[:8], "scope": "route", "how": "route guard"})

    # -- a list of objects ---------------------------------------------------------------
    def table(self, box, prefix: str, guards: list[str], router: str, depth: int = 0) -> None:  # noqa: ANN001
        for c in box.named_children:
            if c.type == "object":
                self.row(c, prefix, guards, router, depth)
            elif c.type == "spread_element" and c.named_children and re.fullmatch(r"[\w$]+", name := _say(c.named_children[0])):
                self.out.mounts.append({"target": name, "prefix": prefix, "line": c.start_point[0] + 1, "on": router, "replaces": False})

    def row(self, n, prefix: str, guards: list[str], router: str, depth: int) -> None:  # noqa: ANN001
        self.left -= 1
        if self.left < 0 or depth > MAX_DEPTH:
            return
        given = {}
        for c in n.named_children:
            if c.type == "pair" and (key := c.child_by_field_name("key")) is not None:
                given[_say(key).strip("\"'")] = c.child_by_field_name("value")
        path = _text_of(given.get("path"))
        if path is None and "path" in given:
            return  # an address that is only known while running
        here, line = _below(prefix, path or ""), n.start_point[0] + 1
        if "path" in given:
            line = given["path"].start_point[0] + 1
        guards = [*guards, *([x for x in re.findall(r"[\w$.]+", _say(given["canActivate"])[:300]) if re.fullmatch(r"[A-Za-z_$][\w$.]*", x)] if "canActivate" in given and "=>" not in _say(given["canActivate"]) else [])]
        if "beforeEnter" in given and re.fullmatch(r"[\w$.]+", _say(given["beforeEnter"])[:100]):
            guards = [*guards, _say(given["beforeEnter"])]
        shown, around = next((_component(given[k]) for k in _SHOWS if k in given), ("", []))
        guards = [*guards, *around]
        below = given.get("children") if given.get("children") is not None else given.get("routes")
        if shown and (path is not None or _say(given.get("index")) == "true") and not (below is not None and not path and "redirect" not in given):
            self._add(here, line, shown, guards, router)
        if (loads := given.get("loadChildren")) is not None:
            whole = _say(loads)[:1000]
            old = re.fullmatch(r"[\"']([^\"'#]+)#(\w+)[\"']", whole)
            if old or (m := _IMPORT.search(whole)):
                picked = None if old else _PICKED.search(whole, m.end())
                name = old[2] if old else picked[3] if picked and picked[3] != "default" else ""
                self.out.mounts.append({"target": f"require:{old[1] if old else m[1]}" + (f"#{name}" if name else ""), "prefix": here, "line": line, "on": router, "replaces": False})
        if below is not None and below.type == "array":
            self.table(below, here, guards, router, depth + 1)
        elif below is not None and below.type in ("identifier", "member_expression"):
            self.out.mounts.append({"target": _say(below)[:80], "prefix": here, "line": line, "on": router, "replaces": False})

    # -- <Route path="/x" element={<X />}> ---------------------------------------------------
    def element(self, n, prefix: str, guards: list[str], depth: int) -> tuple[str, list[str]] | None:  # noqa: ANN001
        """(address, guards) for what stands inside the element, or None when it is not a route."""
        head = n if n.type == "jsx_self_closing_element" else n.child_by_field_name("open_tag") or next((c for c in n.named_children if c.type == "jsx_opening_element"), None)
        name = _say(head.child_by_field_name("name")) if head is not None else ""
        if not re.search(r"(?:^|\.|[a-z])(?:Route|Screen)$", name):
            return None
        given, line = {}, head.start_point[0] + 1
        for a in head.named_children:
            if a.type == "jsx_attribute" and a.named_children:
                value = a.named_children[1] if len(a.named_children) > 1 else None
                given[_say(a.named_children[0])] = value.named_children[0] if value is not None and value.type == "jsx_expression" and value.named_children else value
        shown, around = next((_component(given[k]) for k in (*_SHOWS, "children") if given.get(k) is not None), ("", []))
        if not shown and n.type != "jsx_self_closing_element" and "path" in given:  # <Route path="/x"><Home /></Route>
            inside = [c for c in n.named_children if c.type in ("jsx_element", "jsx_self_closing_element")]
            if len(inside) == 1 and not re.search(r"Route$", _component(inside[0])[0]):
                shown, around = _component(inside[0])
        if shown and not shown.startswith("import:"):
            caller = max((i for i, s in enumerate(self.out.symbols) if s.start_line <= line <= s.end_line and s.kind in ("function", "method")), key=lambda i: self.out.symbols[i].start_line, default=None)
            self.out.calls.append(CallRef(shown.rsplit(".", 1)[-1], line, shown.rpartition(".")[0], caller, "render"))
        if name.endswith("Screen"):
            return None
        path = _text_of(given.get("path"))
        if path is None and given.get("path") is not None:
            return None
        guards = [*guards, *around, *([name] if _KEEPS_OUT.search(name) else [])]
        here = _below(prefix, path or "")
        around_others = n.type != "jsx_self_closing_element" and any(re.match(r"<\w*Route\b", _say(c)) for c in n.named_children)
        if shown and (path is not None or "index" in given) and not (around_others and _KEEPS_OUT.search(shown)):
            self._add(here, line, shown, guards, "")
        elif shown and _KEEPS_OUT.search(shown):  # <Route element={<RequireAuth />}> around others
            guards = [*guards, shown]
        return here, guards

    def visit(self, n, prefix: str = "", guards: list[str] | None = None, router: str = "", depth: int = 0) -> None:  # noqa: ANN001
        stack = [(n, prefix, guards or [], router)]
        while stack and self.left > 0:
            self.left -= 1
            n, prefix, guards, router = stack.pop()
            if n.type == "array" and any(c.type == "object" for c in n.named_children):
                head = next((c for c in n.named_children if c.type == "object"), None)
                said = _say(head)[:3000]
                if _LIST.search(said) and _TABLE.search(_say(n)[:20_000]) and re.match(r"\{\s*(?:/[/*].*?\n\s*)*[\"']?(?:path|name|index|element|component|Component|id|children|title|exact|meta|key)\b", said):
                    self.table(n, prefix, guards, router)
                    continue
            if n.type == "variable_declarator":
                router = _say(n.child_by_field_name("name"))[:60] if n.child_by_field_name("value") is not None and n.child_by_field_name("value").type in ("array", "as_expression", "satisfies_expression") else ""
            elif n.type == "export_statement" and any(c.type in ("array", "satisfies_expression", "as_expression") for c in n.named_children):
                router = "*default"
            elif self.elements and n.type in ("jsx_element", "jsx_self_closing_element") and (inside := self.element(n, prefix, guards, 0)):
                prefix, guards = inside
            stack.extend((c, prefix, guards, router) for c in reversed(n.named_children))


def finish(out: ParsedFile, decoded: str, root) -> None:  # noqa: ANN001
    lists = _LIST.search(decoded) and _TABLE.search(decoded)
    marks = out.language in ("tsx", "jsx", "javascript") and re.search(r"<\w*(?:\.)?(?:Route|Screen)\b", decoded)
    if lists or marks:
        r = _Reader(out, decoded)
        if r.framework or "import(" in decoded:
            r.visit(root)
    if re.search(r"\bscreen\s*:\s*[A-Z]", decoded) and any("navigation" in i.module for i in out.imports):  # React Navigation: { Home: { screen: HomeScreen } }
        for m in re.finditer(r"\bscreen\s*:\s*([A-Z]\w*)\b", decoded):
            line = decoded.count("\n", 0, m.start()) + 1
            around = max((i for i, s in enumerate(out.symbols) if s.start_line <= line <= s.end_line and s.kind in ("function", "method")), key=lambda i: out.symbols[i].start_line, default=None)
            out.calls.append(CallRef(m[1], line, "", around, "render"))
    if "utoload" in decoded:
        autoload(out, decoded)
    if "@Component" in decoded and "@angular/core" in decoded:
        _angular(out, root)


_LAUNCHED = re.compile(r"<(activity|activity-alias)\b((?:(?!</\1>).)*?)</\1>", re.S)


def android(out: ParsedFile, decoded: str) -> None:
    """The screen that opens when somebody taps the icon, from AndroidManifest.xml."""
    for m in _LAUNCHED.finditer(decoded):
        named = re.search(r"android:(?:targetActivity|name)=\"([\w.$]+)\"", m[2])
        if named and "android.intent.action.MAIN" in m[2] and "android.intent.category.LAUNCHER" in m[2]:
            out.wires.append({"kind": "android", "line": decoded.count("\n", 0, m.start()) + 1, "name": named[1].rsplit(".", 1)[-1]})


_AUTOLOAD = re.compile(r"\.register\(\s*(?:\w*[aA]uto[lL]oad\w*)\s*,\s*\{(.{0,600}?)\}\s*\)", re.S)


def autoload(out: ParsedFile, decoded: str) -> None:
    """``register(autoload, { dir: join(here, "routes") })`` of Fastify: folders become parts of the address."""
    for m in _AUTOLOAD.finditer(decoded):
        where = re.search(r"\bdir\s*:\s*(.*?)(?:,\s*\n|\n|$)", m[1])
        if where and (parts := re.findall(r"[\"'`]([^\"'`$]+)[\"'`]", where[1])):
            prefix = re.search(r"\bprefix\s*:\s*[\"'`]([^\"'`$]+)", m[1])
            out.wires.append({"kind": "autoload", "line": decoded.count("\n", 0, m.start()) + 1, "dir": "/".join(parts), "prefix": prefix[1] if prefix else ""})


def autoloads(k: Linker) -> list[tuple[str, str]]:
    return [(posixpath.normpath(posixpath.join(posixpath.dirname(p), w["dir"])), w["prefix"]) for p, pf in k.code.items() for w in pf.wires if w["kind"] == "autoload"]


def autoloaded(path: str, folders: list[tuple[str, str]]) -> str:
    """What the folders between the loaded folder and this file add to its addresses."""
    for folder, prefix in folders:
        if path.startswith(folder + "/"):
            steps = posixpath.dirname(path[len(folder) + 1:]).split("/")
            return "/".join(x for x in (prefix.strip("/"), *("{" + s[1:] + "}" if s[:1] == "_" else s for s in steps)) if x)
    return ""


def tags(source: str, first: int = 1) -> list[list]:
    """Elements with a name of their own in a template: ``<app-header>``."""
    found, seen = [], set()
    for m in _CUSTOM.finditer(source):
        if m[1] not in seen and len(found) < 300:
            seen.add(m[1])
            found.append([m[1], first + source.count("\n", 0, m.start())])
    return found


def _angular(out: ParsedFile, root) -> None:  # noqa: ANN001
    stack, left = [root], 5000
    while stack and (left := left - 1) > 0:
        n = stack.pop()
        if n.type != "decorator":
            stack.extend(c for c in n.named_children if n.type in ("program", "export_statement", "class_declaration", "decorator", "statement_block"))
            continue
        call = n.named_children[0] if n.named_children else None
        if call is None or call.type != "call_expression" or _say(call.child_by_field_name("function")) not in ("Component", "Directive"):
            continue
        line = n.end_point[0] + 1
        i = min((i for i, s in enumerate(out.symbols) if s.kind == "class" and s.name_line >= line), key=lambda i: out.symbols[i].name_line, default=None)
        box = next((c for c in call.child_by_field_name("arguments").named_children if c.type == "object"), None)
        if i is None or box is None:
            continue
        given = {_say(c.child_by_field_name("key")): c.child_by_field_name("value") for c in box.named_children if c.type == "pair"}
        if names := re.findall(r"(?:^|,)\s*([a-z][\w-]*)\s*(?=,|$)", _text_of(given.get("selector")) or ""):
            out.wires.append({"kind": "selector", "line": line, "symbol": i, "names": names})
        if (t := given.get("template")) is not None and (shown := tags(_say(t), t.start_point[0] + 1)):
            out.wires.append({"kind": "tags", "line": line, "symbol": i, "tags": shown})
        if url := _text_of(given.get("templateUrl")):
            out.wires.append({"kind": "template", "line": given["templateUrl"].start_point[0] + 1, "symbol": i, "path": url})


# ---- all files ------------------------------------------------------------------------------------
def flat_route(name: str) -> str | None:
    """The address in a file name of Remix: ``notes.$noteId.edit`` is ``/notes/{noteId}/edit``. None for something that is no route."""
    steps = []
    for step in re.split(r"[./](?![^\[]*\])", name):
        if step in ("index", "_index", "route") or step.startswith("_"):  # a layout without an address of its own
            continue
        step = re.sub(r"\[([^\]]*)\]", r"\1", step.removesuffix("_"))
        step = re.sub(r"^\(\$?(.*)\)$", lambda m: ("$" if "$" in m[0] else "") + m[1], step)
        steps.append("{rest}" if step == "$" else "{" + step[1:] + "}" if step.startswith("$") else step)
    return "/" + "/".join(steps)


def by_place(k: Linker, path: str, pf: ParsedFile) -> list[tuple[str, str, int, str, int | None, str]]:
    """(method, address, line, handler, symbol, framework) of what a framework finds by where the file lies."""
    out: list[tuple[str, str, int, str, int | None, str]] = []
    top = {s.name: i for i, s in reversed(list(enumerate(pf.symbols))) if s.parent is None}
    if m := re.match(r"(.*?(?:^|/)app)/routes/(.+)\.[jt]sx?$", path):
        if not any(f"{m[1]}/root.{x}" in k.paths for x in ("tsx", "jsx", "ts", "js")) or re.search(r"\.(?:test|spec|server|client)$", m[2]):
            return out
        name = m[2]
        if "/" in name and name.rsplit("/", 1)[1] == "route":  # notes.$id/route.tsx, beside files that only it uses
            name = name.rsplit("/", 1)[0]
        elif "/" in name and any(p.startswith(posixpath.dirname(path) + "/route.") for p in k.by_dir.get(posixpath.dirname(path), ())):
            return out
        where = flat_route(name)
        page = top.get(pf.default_export)
        if page is not None:
            out.append(("GET", where, pf.symbols[page].start_line, pf.default_export, page, "Remix page"))
        elif "loader" in top:
            out.append(("GET", where, pf.symbols[top["loader"]].start_line, "loader", top["loader"], "Remix"))
        if "action" in top:
            out.append(("POST", where, pf.symbols[top["action"]].start_line, "action", top["action"], "Remix"))
    elif (m := re.search(r"(?:^|/)routes/((?:[^/]+/)*)\+page\.server\.[jt]s$", path)) and "actions" in top:
        where = "/" + "/".join(re.sub(r"\[(\w+)=\w+\]", r"[\1]", x) for x in m[1].split("/") if x and not re.fullmatch(r"\(.*\)", x))
        a = pf.symbols[top["actions"]]
        inside = [(i, s) for i, s in enumerate(pf.symbols) if a.start_line <= s.start_line <= a.end_line and s.kind in ("function", "method") and i != top["actions"] and not any(
            o.start_line <= s.start_line and s.end_line <= o.end_line and o is not s and o is not a and o.kind in ("function", "method") and o.start_line >= a.start_line for o in pf.symbols)]
        out += [("POST", where, s.start_line, s.name, i, "SvelteKit") for i, s in inside]
    elif m := re.search(r"(?:^|/)server/(api|routes)/(.+?)(?:\.(get|post|put|patch|delete|head|options))?\.[jt]s$", path):
        if any(p.startswith("nuxt.config.") or p.startswith("nitro.config.") for p in k.by_base):
            steps = "/".join(x for x in ((m[1] if m[1] == "api" else ""), re.sub(r"(^|/)index$", "", m[2])) if x)
            i = top.get(pf.default_export)
            out.append(((m[3] or "any").upper(), re.sub(r"\[\.\.\.\]", "{rest}", steps), pf.symbols[i].start_line if i is not None else 1, pf.default_export, i, "Nuxt server"))
    elif (m := re.search(r"(?:^|/)src/pages/(.+)\.(astro|md|mdx|html|ts|js)$", path)) and any(p.startswith("astro.config.") for p in k.by_base):
        if any(x.startswith("_") for x in m[1].split("/")):
            return out
        where = re.sub(r"(^|/)index$", "", m[1])
        if m[2] in ("ts", "js"):
            out += [("ANY" if s.name == "ALL" else s.name, where, s.start_line, s.name, i, "Astro") for s, i in ((pf.symbols[i], i) for n, i in top.items() if n in (*VERBS, "ALL"))]
        else:
            i = top.get(pf.default_export)
            out.append(("GET", where, 1, pf.default_export, i, "Astro page"))
    return out


def _nuxt_names(path: str) -> list[str]:
    """``components/media/Card.vue`` is ``MediaCard`` in every template of a Nuxt project."""
    m = re.search(r"(?:^|/)components/(.+)\.vue$", path)
    if not m:
        return []
    up = lambda s: "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", s))  # noqa: E731
    *folders, last = re.sub(r"\.(?:client|server|global)$", "", m[1]).split("/")
    words, name = [up(f) for f in folders if not f.startswith("(")], up(last)
    if last.lower() == "index" and words:
        name = ""
    for i in range(len(words)):  # base/BaseButton is BaseButton and not BaseBaseButton
        if name.startswith("".join(words[i:])):
            words = words[:i]
            break
    full = "".join(words) + name
    return [full, f"Lazy{full}"]


def link(k: Linker) -> None:
    """What templates show without importing it."""
    known = {(e.src_symbol or e.src_file, e.dst_symbol) for e in k.out.edges if e.kind == "renders"}

    def add(path: str, src: SymRef | None, to: SymRef, line: int, conf: float, how: str, label: str) -> None:
        if (key := (src or path, to)) not in known and src != to:
            known.add(key)
            k.out.edges.append(Edge("renders", path, to[0], src, to, line, conf, how, label))

    selectors: dict[str, list[SymRef]] = defaultdict(list)
    pages: list[tuple[str, dict]] = []
    for path, pf in k.code.items():
        for w in pf.wires:
            if w["kind"] == "selector":
                for name in w["names"]:
                    selectors[name].append((path, w["symbol"]))
            elif w["kind"] in ("tags", "template"):
                pages.append((path, w))
    for path, w in pages if selectors else ():
        if w["kind"] == "template":
            html = posixpath.normpath(posixpath.join(posixpath.dirname(path), w["path"]))
            if html in k.paths:
                k.out.edges.append(Edge("renders", path, html, (path, w["symbol"]), None, w["line"], 1.0, "templateUrl", "template"))
                for name, _ in next((x["tags"] for x in k.files[html].wires if x["kind"] == "tags"), ()):
                    if len(hits := [r for r in selectors.get(name, ()) if k._can_reach(path, r[0])]) == 1:
                        add(path, (path, w["symbol"]), hits[0], w["line"], 0.95, f"in its template {posixpath.basename(html)}"[:80], name)
            continue
        for name, line in w["tags"]:
            hits = [r for r in selectors.get(name, ()) if k._can_reach(path, r[0])]
            if len(hits) == 1:
                add(path, (path, w["symbol"]) if w.get("symbol") is not None else None, hits[0], line, 0.95, "selector used in the template", name)
    roots = [posixpath.dirname(p) for p in k.paths if re.match(r"nuxt\.config\.\w+$", posixpath.basename(p))]
    if not roots:
        return
    named: dict[str, list[SymRef]] = defaultdict(list)
    for path, pf in k.code.items():
        if pf.default_export in k.top[path] and "component" in pf.flags:
            for name in _nuxt_names(path):
                named[name.lower()].append((path, k.top[path][pf.default_export]))
    for path, pf in k.code.items():
        if "component" not in pf.flags:
            continue
        for c in pf.calls:
            if c.kind != "render" or c.receiver or c.name in k.bindings.get(path, {}):
                continue
            hits = named.get(c.name.replace("-", "").lower(), ())
            if len(hits) == 1:
                add(path, (path, c.caller) if c.caller is not None else None, hits[0], c.line, 0.95, "component of this Nuxt project, by its place", c.name)

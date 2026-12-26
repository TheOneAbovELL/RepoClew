"""Framework-specific analysis: HTTP routes, HTTP clients, data models and external services.

Everything here is pattern matching over syntax, so each fact carries the framework
pattern that produced it and is labelled as such in the interface.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import (
    config_links,
    configuring,
    events,
    frameworks_more,
    operations,
    pages,
    requesters,
    rust_routes,
    stages,
    wiring,
)
from .model import FUNCTION_KINDS, CallRef, EndpointRef, HttpCall, ParsedFile, Symbol

MAX_LINE, MAX_BODY = 400, 1500  # characters of a line and lines of a type that patterns look at
VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
_JS = {"javascript", "jsx", "typescript", "tsx"}
_ROUTER = re.compile(r"^\*default$|(^|[._])(app|router|routes?|server|fastify|api|mux|group|engine|r|e|g|v\d)$|Router$|Routes$|Mux$|^(Route|Router)$|Group$", re.I)
_CLIENT = re.compile(r"(axios|requests|httpx|http|client|api|session|ky|got|superagent|\$http|fetcher|rest)$", re.I)
_CLIENT_FN = re.compile(r"^(fetch|\$fetch|ofetch|useFetch|useSWR|axios|request|apiFetch|apiRequest|fetchJson|fetchJSON|http|api|call_?api|send_?request)$|(request|fetch)$", re.I)
_IDENT = re.compile(r"^[\w$.:\\@]+$")


def scannable(src: bytes) -> list[str]:
    """The source as lines that are safe to search with patterns: no very long line, no long run of blanks.

    Patterns that look for a name followed by something else take quadratic time on such input.
    """
    return [re.sub(r"\s{9,}(?=\S)", "        ", ln[:MAX_LINE]).rstrip() for ln in src.decode("utf-8", "replace").splitlines()]


def norm_path(path: str) -> str:
    """Bring route syntaxes to one form: ``/orders/{id}``."""
    if "(?P<" in path or "^" in path:                         # Django regular expressions
        path = re.sub(r"\(\?P<(\w+)>[^()]*\)", r"{\1}", path).replace("^", "").replace("$", "")
    path = re.sub(r"\$\{[^}]*\}", "{}", path.split("?")[0].split("#")[0])
    path = re.sub(r"<(?:[^<>:]+:)?(\w+)>", r"{\1}", path)    # Flask, Django
    path = re.sub(r"(?:(?<=/)|^):(\w+)\??", r"{\1}", path)          # Express, Rails, Gin
    path = re.sub(r"\{\*{0,2}(\w*)[:?=][^{}]*\}", r"{\1}", path)  # Starlette, ASP.NET, Laravel
    path = re.sub(r"\[{1,2}(?:\.\.\.)?(\w+)\]{1,2}", r"{\1}", path)     # Next.js
    path = re.sub(r"/{2,}", "/", "/" + path.strip("/"))
    return path


def join_path(*parts: str) -> str:
    return norm_path("/".join(p.strip("/") for p in parts if p))


def _ancestors(args, name_of) -> list:  # noqa: ANN001
    """Calls that this call is written inside of, outermost first: route groups, namespaces, scopes."""
    out, node = [], args.parent.parent if args.parent is not None else None
    for _ in range(60):
        if node is None:
            break
        if "call" in node.type and (name := name_of(node)):
            out.append((name, node))
        node = node.parent
    return out[::-1]


def _expression(whole: str) -> str:
    """The value of ``prefix=settings.API``, when it is one name."""
    m = re.search(r"\b(?:url_)?prefix\s*=\s*([A-Za-z_][\w.]*)\s*(?=[,)]|$)", whole)
    return m[1] if m else ""


def _router(out: ParsedFile, var: str, line: int, unsure: bool = False, expr: str = "") -> None:
    """A router that has no address of its own: it counts from where it is mounted."""
    if var:
        out.wires.append({"kind": "router", "line": line, "on": var, "unsure": unsure, "expr": expr})


_PATHLIKE = re.compile(r"(?:path|prefix|base|url|uri|route|root|mount|version|api|endpoint)\w*$", re.I)


def _computed(n, text) -> bool:  # noqa: ANN001
    """An argument that stands where an address belongs and is not written as plain text."""
    if n.type in ("template_string", "binary_expression", "binary_operator", "concatenated_string"):
        return True
    raw = _short(n, text, 120)
    return n.type in ("identifier", "member_expression", "attribute", "selector_expression", "subscript_expression") and (raw.isupper() or _PATHLIKE.search(raw) is not None and not raw.lower().endswith("router"))


def _objects(n, text) -> list[dict]:  # noqa: ANN001
    """``[{ path: "/pets", route: pets }, …]`` or ``{ "/pets": pets }`` as rows of written values."""
    if n.type == "array":
        rows = []
        for c in n.named_children[:200]:
            if c.type == "object":
                rows.append({_short(p.child_by_field_name("key"), text, 60).strip("\"'"): _short(p.child_by_field_name("value"), text, 200) for p in c.named_children if p.type == "pair"}
                            | {text(p): text(p) for p in c.named_children if p.type == "shorthand_property_identifier"})
            elif c.type == "array":
                rows.append({str(i): _short(x, text, 200) for i, x in enumerate(c.named_children[:6])})
        return rows
    if n.type == "object":
        return [{"0": _short(p.child_by_field_name("key"), text, 100), "1": _short(p.child_by_field_name("value"), text, 200)} for p in n.named_children[:200] if p.type == "pair"]
    return []


def _table_of(ref: CallRef, args, text) -> tuple[str, list[dict]] | None:  # noqa: ANN001
    """The loop variable around ``router.use(r.path, r.route)``, and the rows that it goes through."""
    node, inner = args.parent, None
    for _ in range(8):
        node, inner = node.parent, node
        if node is None:
            return None
        source = left = None
        if node.type == "for_in_statement":
            left, source = node.child_by_field_name("left"), node.child_by_field_name("right")
        elif node.type == "arguments" and inner.type in ("arrow_function", "function_expression"):
            callee = node.parent.child_by_field_name("function")
            if callee is None or callee.type != "member_expression" or text(callee.child_by_field_name("property")) not in ("forEach", "map"):
                return None
            left, source = inner.child_by_field_name("parameters") or inner.child_by_field_name("parameter"), callee.child_by_field_name("object")
        if source is None:
            continue
        while source.type in ("parenthesized_expression", "as_expression") and source.named_children:
            source = source.named_children[0]
        if source.type == "call_expression" and _short(source, text, 40).startswith("Object.entries("):
            source = source.child_by_field_name("arguments").named_children[0]
        if source.type == "identifier":  # the table stands somewhere above in this file
            name, top = text(source), node
            while top.parent is not None:
                top = top.parent
            stack = list(top.named_children[:3000])
            source = None
            while stack and source is None:
                c = stack.pop()
                if c.type == "variable_declarator" and text(c.child_by_field_name("name")) == name:
                    source = c.child_by_field_name("value")
                elif c.type in ("lexical_declaration", "variable_declaration", "export_statement"):
                    stack += c.named_children
            if source is None:
                return "", []
        return _short(left, text, 200).strip("() "), _objects(source, text)
    return None


def _from_table(out: ParsedFile, ref: CallRef, args, items: list, text) -> bool:  # noqa: ANN001
    """Routers that are listed in a table and mounted in a loop. False when this is an ordinary call."""
    written = [_short(i, text, 120) for i in items]
    if len(items) != 2 or any(i.type not in ("identifier", "member_expression", "subscript_expression") for i in items):
        return False
    found = _table_of(ref, args, text)
    if not found or not found[0] and not found[1] and not _computed(items[0], text):
        return False
    var, rows = found
    names = {}  # as written in the call -> key of the row
    if m := re.fullmatch(r"\{(.*)\}", var, re.S):
        names = {(b or a): a for a, b in re.findall(r"(\w+)(?:\s*:\s*(\w+))?", m[1])}
    elif m := re.fullmatch(r"\[(.*)\]", var, re.S):
        names = {x.strip(): str(i) for i, x in enumerate(m[1].split(","))}
    keys = [names.get(w) or (m[1] if (m := re.fullmatch(rf"{re.escape(var)}(?:\.(\w+)|\[[\"']?(\w+)[\"']?\])", w)) else None) for w in written]
    if None in keys:
        return False
    for row in rows:
        prefix, target = (row.get(k, "") for k in keys)
        _mount(out, ref, target, prefix.strip("\"'`") if prefix[:1] in "\"'`" else "", unsure=prefix[:1] not in ("'", '"', "`") or "${" in prefix)
    return True


def _set_prefix(out: ParsedFile, var: str, prefix: str, line: int = 0) -> None:
    """Give a router variable a prefix. A reused name keeps the routes already registered under its old prefix."""
    old = out.prefixes.get(var)
    if line and any(w["kind"] == "group" and w["on"] == var and w["line"] < line for w in out.wires):  # r := e.Group("/one") and further down r := e.Group("/two")
        name = f"{var}#{sum(k.startswith(var + '#') for k in out.prefixes) + 1}"
        out.prefixes[name] = old or ""
        for w in out.wires:
            if w["line"] < line:
                w.update({k: name for k in ("on", "parent") if w.get(k) == var})
        for e in out.endpoints:
            if e.router == var:
                e.router = name
        out.prefixes[var] = prefix
        return
    if old is not None and old != prefix:
        for e in out.endpoints:
            if e.router == var:
                e.path, e.router = join_path(old, e.path), ""
    out.prefixes[var] = prefix


def _assigned_to(node, text) -> str:  # noqa: ANN001
    """The variable that receives the result of this call, through ``.Subrouter()``-like chains."""
    for _ in range(6):
        node = node.parent
        if node is None or "block" in node.type:
            return ""
        left = node.child_by_field_name("left") or (node.child_by_field_name("name") if "declarator" in node.type or node.type == "var_spec" else None)
        if left is not None:
            return text(left)[:60]
    return ""


def _mount(out: ParsedFile, ref: CallRef, target: str, prefix: str, replaces: bool = False, unsure: bool = False, expr: str = "") -> None:
    if m := re.match(r"^require\(\s*[\"']([^\"']+)[\"']\s*\)", target):
        target = "require:" + m[1]
    elif m := re.match(r"^(\w+)\.routes\(\)$", target):  # koa-router
        target = m[1]
    elif not _IDENT.match(target):
        return
    out.mounts.append({"target": target, "prefix": prefix, "line": ref.line, "on": ref.receiver, "replaces": replaces} | ({"symbol": ref.caller} if ref.caller is not None else {}) | ({"unsure": True, "expr": expr} if unsure else {}))


_RESOURCE = [("GET", "", "index"), ("GET", "/create", "create"), ("POST", "", "store"), ("GET", "/{id}", "show"), ("GET", "/{id}/edit", "edit"), ("PUT", "/{id}", "update"), ("DELETE", "/{id}", "destroy")]
_RAILS = [("GET", "", "index"), ("GET", "/new", "new"), ("POST", "", "create"), ("GET", "/{id}", "show"), ("GET", "/{id}/edit", "edit"), ("PATCH", "/{id}", "update"), ("DELETE", "/{id}", "destroy")]
_DRF = [("GET", "", "list"), ("POST", "", "create"), ("GET", "/{id}", "retrieve"), ("PUT", "/{id}", "update"), ("DELETE", "/{id}", "destroy")]


def on_call(out: ParsedFile, ref: CallRef, args, text, lang: str) -> None:  # noqa: ANN001
    name, recv = ref.name, ref.receiver
    items = [a for a in args.named_children if a.type not in ("comment", "line_comment")]
    last = _short(items[-1], text) if items else ""
    handler = last if _IDENT.match(last) else ""
    events.on_call(out, ref, args, items, text, lang, handler)
    if lang not in _JS:
        wiring.on_call(out, ref, args, items, text, lang)
    if lang in _JS:
        given = ref.receiver
        if ref.name.lower() in _CHAINED and "(" in given and (made := _made_in_chain(args, text)):
            ref.receiver = made
        wiring.on_call(out, ref, args, items, text, lang)
        done = _js_routes(out, ref, args, items, text, handler)
        ref.receiver = given
    elif lang == "python":
        done = _python_routes(out, ref, args, items, text)
    elif lang == "go":
        done = _go_routes(out, ref, args, items, text, handler)
    elif lang == "php":
        done = _laravel(out, ref, args, items, text, last)
    elif lang == "csharp":
        done = _aspnet(out, ref, args, items, text, handler)
    elif lang == "ruby":
        done = _rails_routes(out, ref, args, items, text)
    else:
        done = False
        if name == "to" and last.endswith(".class") and (m := re.search(r"\bbind\((\w+)\.class\)$", recv)):  # Guice
            out.bindings[m[1]] = last.removesuffix(".class")
    if not done:
        _http_client(out, ref, args, text)
        requesters.note(out, ref, args, text)


_CHAINED = VERBS | {"all", "use", "route", "register"}


def _made_in_chain(args, text) -> str:  # noqa: ANN001
    """The name of a router that is built in one expression: ``const api = Router().use(users).get("/", list)``.
    ``*default`` when the file exports the expression itself."""
    node = args.parent
    for _ in range(300):  # down to where the chain starts
        member = node.child_by_field_name("function") if node is not None and node.type == "call_expression" else None
        if member is None or member.type != "member_expression" or re.search(r"\.Router$", text(member)[-20:]):
            break
        node = member.child_by_field_name("object")
    start = node.child_by_field_name("function") or node.child_by_field_name("constructor") if node is not None and node.type in ("call_expression", "new_expression") else None
    if start is None or not re.fullmatch(r"(?:\w+\.)?(?:Router|KoaRouter|Hono|Elysia)|express|fastify", _short(start, text, 80)):
        return ""
    node = args.parent
    while node.parent is not None and node.parent.type in ("member_expression", "call_expression", "await_expression", "parenthesized_expression") and not (node.parent.type == "call_expression" and node.parent.child_by_field_name("function") != node):
        node = node.parent
    up = node.parent
    if up is None:
        return ""
    if up.type == "variable_declarator":
        return text(up.child_by_field_name("name"))[:60]
    return "*default" if up.type in ("export_statement", "return_statement") else ""


def _short(node, text, limit: int = 200) -> str:  # noqa: ANN001
    """The text of a node, or its start when it is long. Reading only what is needed keeps nested calls cheap."""
    return text(node)[:limit] if node.end_byte - node.start_byte < 20_000 else ""


def _js_routes(out: ParsedFile, ref: CallRef, args, items: list, text, handler: str) -> bool:  # noqa: ANN001
    name, recv, arg0, low = ref.name, ref.receiver, ref.arg0, ref.name.lower()
    if name == "basePath" and arg0.startswith("/") and (var := _assigned_to(args, text)):  # Hono
        _set_prefix(out, var, join_path(out.prefixes.get(recv, ""), arg0))
        return True
    if low in VERBS | {"all"} and items:
        if chain := wiring.route_chain(args, text):  # router.route("/x").get(a).post(b)
            out.endpoints.append(EndpointRef(low.upper(), chain[1], ref.line, handler, "Express-style", chain[0], ref.caller))
            return True
        if arg0.startswith("/") and len(items) >= 2 and (_ROUTER.search(recv) or any(w["kind"] == "maker" and w["on"] == recv for w in out.wires)) and items[-1].type != "object":
            out.endpoints.append(EndpointRef(low.upper(), arg0, ref.line, handler, "Express-style", recv, ref.caller))
            return True
    if name in ("Router", "KoaRouter") and (var := _assigned_to(args, text)):
        _router(out, var, ref.line)
    if name in ("Hono", "Elysia", "OpenAPIHono") and (var := _assigned_to(args, text)):  # const user = new Hono()
        out.wires.append({"kind": "maker", "line": ref.line, "on": var})
    if name == "use" and items and _ROUTER.search(recv):
        if _from_table(out, ref, args, items, text):
            return True
        prefix = arg0 if arg0.startswith("/") else ""
        unsure = "${" in prefix or not prefix and len(items) > 1 and _computed(items[0], text)
        for item in items[1:] if prefix or unsure else items:
            _mount(out, ref, _short(item, text), prefix.split("${")[0].rstrip("/") if unsure else prefix, unsure=unsure, expr="" if prefix else _short(items[0], text, 120))
        return True
    if name == "route" and arg0.startswith("/") and len(items) == 2 and handler:  # Hono
        _mount(out, ref, handler, arg0)
        return True
    if name == "register" and items and _ROUTER.search(recv):  # Fastify
        prefix = re.search(r"\bprefix\s*:\s*[\"']([^\"']+)", _short(items[-1], text, 300))
        _mount(out, ref, _short(items[0], text), prefix[1] if prefix else "")
        return True
    if name in ("Router", "KoaRouter", "Hono") and items and (prefix := re.search(r"\bprefix\s*:\s*[\"']([^\"']+)", _short(items[0], text, 300))):
        if var := _assigned_to(items[0].parent, text):
            _set_prefix(out, var, prefix[1])
        return True
    if name == "setGlobalPrefix" and items:
        out.prefixes["*nest"] = arg0
        if not arg0:
            _router(out, "*nest", ref.line, True, _short(items[0], text, 120))
        return True
    return False


def _gone_through(node, name: str, text) -> list[str]:  # noqa: ANN001
    """``for r in (a.router, b.router): app.include_router(r)`` connects each of them, not one that is called ``r``."""
    at = node.parent
    while at is not None and at.type not in ("function_definition", "module"):
        if at.type == "for_statement" and (left := at.child_by_field_name("left")) is not None and text(left) == name:
            right = at.child_by_field_name("right")
            named = [text(c) for c in right.named_children if c.type in ("identifier", "attribute")] if right is not None and right.type in ("tuple", "list", "set") else []
            return named[:60] or [name]
        at = at.parent
    return [name]


def _python_routes(out: ParsedFile, ref: CallRef, args, items: list, text) -> bool:  # noqa: ANN001
    name, recv, arg0 = ref.name, ref.receiver, ref.arg0
    if not items:
        return False
    if name in ("include_router", "register_blueprint"):
        prefix = re.search(r"\b(?:url_)?prefix\s*=\s*[\"']([^\"']*)", _short(args, text, 600))
        unsure = not prefix and re.search(r"\b(?:url_)?prefix\s*=\s*(?!None\b)\S", _short(args, text, 600)) is not None
        for target in _gone_through(args, _short(items[0], text), text):
            _mount(out, ref, target, prefix[1] if prefix else "", replaces=name == "register_blueprint" and prefix is not None, unsure=unsure, expr=_expression(_short(args, text, 600)))
        return True
    if name in ("APIRouter", "Blueprint"):
        prefix = re.search(r"\b(?:url_)?prefix\s*=\s*[\"']([^\"']+)", _short(args, text, 600))
        var = _assigned_to(args.parent, text)
        _router(out, var, ref.line, not prefix and re.search(r"\b(?:url_)?prefix\s*=\s*(?!None\b|[\"']{2})\S", _short(args, text, 600)) is not None, _expression(_short(args, text, 600)))
        if prefix and var:
            _set_prefix(out, var, prefix[1])
        return True
    if name in ("Depends", "Security") and _IDENT.match(target := _short(items[0], text).partition("(")[0]):  # Depends(user), Depends(allow("admin"))
        out.calls.append(CallRef(target.rsplit(".", 1)[-1], ref.line, target.rpartition(".")[0], ref.caller, "depends"))
        return True
    if name == "add_url_rule" and arg0:
        whole = _short(args, text, 600)
        view = re.search(r"\bview_func\s*=\s*([\w.]+)", whole)
        target = view[1] if view else _short(items[2], text) if len(items) > 2 and items[2].type != "keyword_argument" else ""
        for method in re.findall(r"[\"'](GET|POST|PUT|PATCH|DELETE)[\"']", whole) or ["GET"]:
            out.endpoints.append(EndpointRef(method, arg0, ref.line, target.removesuffix(".as_view"), "Flask", recv, None))
        return True
    if name == "register" and recv.endswith("router") and len(items) >= 2:
        view = _short(items[1], text)
        for method, tail, action in _DRF:
            out.endpoints.append(EndpointRef(method, arg0.strip("^/$") + tail, ref.line, f"{view}.{action}", "Django REST framework", recv, None))
        return True
    if name in ("path", "re_path", "url") and not recv and len(items) >= 2 and args.parent.parent is not None and args.parent.parent.type in ("list", "assignment"):
        view = _short(items[1], text, 300)
        if view.startswith("include("):
            if m := re.match(r"include\(\s*\(?\s*(?:[\"']([\w.]+)[\"']|([\w.]+))", view):
                out.mounts.append({"target": m[1] or m[2], "prefix": arg0, "line": ref.line, "on": "", "replaces": False} | ({} if arg0 or items[0].type == "string" else {"unsure": True, "expr": _short(items[0], text, 120)}))
        else:
            out.endpoints.append(EndpointRef("ANY", arg0, ref.line, wiring.unwrapped(view)[1].split(".as_view(")[0], "Django", "", None))
        return True
    return False


def _go_routes(out: ParsedFile, ref: CallRef, args, items: list, text, handler: str) -> bool:  # noqa: ANN001
    name, recv, arg0, low = ref.name, ref.receiver, ref.arg0, ref.name.lower()
    _handed_groups(out, ref, items, text)
    chain = _short(args.parent.child_by_field_name("function"), text, 4000) if args.parent is not None and args.parent.child_by_field_name("function") is not None else ""
    base, before, more = _go_chain(chain, recv)  # r.Group("/user").Use(need).POST("", add)
    if name == "Group" and items and (var := _assigned_to(args.parent, text)):
        out.wires.append({"kind": "group", "line": ref.line, "on": var, "parent": base} | ({"unsure": True} if not arg0 and items[0].type != "interpreted_string_literal" else {}))
    if name in ("Group", "PathPrefix") and (arg0.startswith("/") or name == "Group" and items) and (var := _assigned_to(args.parent, text)):
        _set_prefix(out, var, join_path(out.prefixes.get(base, ""), *before, arg0) if arg0 or before else out.prefixes.get(base, ""), ref.line)
        return True
    if name == "Mount" and arg0.startswith("/") and len(items) == 2:
        _mount(out, ref, _short(items[1], text).removesuffix("()"), arg0)
        return True
    unsure = ""
    if not arg0 and items and items[0].type == "call_expression" and name in ("HandleFunc", "Handle", "PathPrefix", *(v.upper() for v in VERBS)) and (m := re.fullmatch(r"([\w.]+)\(\s*\"(/[^\"]*)\"\s*\)", _short(items[0], text))):
        unsure, arg0 = m[1], m[2]  # r.HandleFunc(s.prefixed("/version"), show)
        ref.arg0 = arg0
    elif not arg0 and items and items[0].type == "binary_expression" and name in ("HandleFunc", "Handle", *(v.upper() for v in VERBS)) and (m := re.fullmatch(r"([\w.]+)\s*\+\s*\"(/[^\"]*)\"", _short(items[0], text))):
        unsure, arg0 = m[1], m[2]  # r.HandleFunc(baseURL+"/cart", show)
        ref.arg0 = arg0
    method, path, fw = "", arg0, "net/http"
    empty = bool(items) and items[0].type in ("interpreted_string_literal", "raw_string_literal") and not arg0
    if name in ("HandleFunc", "Handle") and arg0:
        if low == "handle" and arg0.lower() in VERBS and len(items) >= 3:  # Gin: Handle("GET", "/x", h)
            method, path, fw = arg0.upper(), _short(items[1], text).strip('"`'), "Gin/Echo/Chi"
        else:
            method, _, path = arg0.rpartition(" ")
            around = args.parent.parent  # gorilla/mux: HandleFunc("/x", h).Methods("GET")
            if around is not None and around.type == "selector_expression" and (m := re.search(r'\.Methods\(\s*"(\w+)"', _short(around.parent, text, 20_000)[-120:])):
                method = m[1]
            elif around is not None and around.type == "selector_expression" and (m := re.search(r"\.Methods\(([^()]*)\)", _short(around.parent, text, 20_000)[-200:])):
                method = ",".join(x.upper() for x in re.findall(r"\bMethod(\w+)|\"(\w+)\"", m[1]) for x in x if x)
    elif name == "Match" and len(items) >= 3 and items[0].type == "composite_literal" and items[1].type in ("interpreted_string_literal", "raw_string_literal"):  # Match([]string{"GET", "PUT"}, "/x", h)
        path, fw = _short(items[1], text).strip('"`'), "Gin/Echo/Chi"
        method = ",".join(dict.fromkeys(m.upper() for m in re.findall(r'"(\w+)"|\bMethod(\w+)', _short(items[0], text, 400)) for m in m if m.lower() in VERBS))
    elif name.isupper() and low in VERBS and len(items) >= 2 and re.fullmatch(r"[\w:*{}][\w:*{}/.-]*", arg0) and _go_router(out, args, text, base, bool(before), False):  # g.GET("dogs", h)
        method, path, fw = low.upper(), "/" + arg0, "Gin/Echo/Chi"
    elif (name.isupper() or name.capitalize() == name) and low in VERBS and len(items) >= 2 and (arg0.startswith("/") or empty) and _go_router(out, args, text, base, bool(before), name.isupper() and arg0 != ""):
        method, fw = low.upper(), "Gin/Echo/Chi"
    else:
        return False
    if more:
        out.wires.append({"kind": "guard", "line": ref.line, "names": more[:20], "scope": "route", "how": "middleware"})
    recv = base if before or base in out.prefixes or base != recv else recv
    called = lambda n: _short(n.child_by_field_name("function"), text).rsplit(".", 1)[-1] if n.child_by_field_name("function") is not None else ""  # noqa: E731
    outer = [re.match(r'\(\s*"([^"]*)"', text(node.child_by_field_name("arguments"))[:200]) for n, node in _ancestors(args, called) if n == "Route"]
    if len(items) > 2 and any("labstack/echo" in i.module for i in out.imports) and _IDENT.match(first := _short(items[2 if name == "Match" else 1], text)):
        handler = first  # echo names the handler first and the middleware after it
    for one in (method or "ANY").split(","):
        out.endpoints.append(EndpointRef(one, join_path(*(m[1] for m in outer if m), *before, path) if any(outer) or before else path, ref.line, handler, fw, recv, ref.caller, unsure=bool(unsure)))
    return True


def _handed_groups(out: ParsedFile, ref: CallRef, items: list, text) -> None:  # noqa: ANN001
    """``users.Register(v1.Group("/users"))``: the group gets a name, so that the function's routes can be put below it."""
    for at, item in enumerate(items[:8]):
        if item.type != "call_expression" or item.end_byte - item.start_byte > 400:
            continue
        if m := re.match(r"(\w+(?:\.\w+)*)\.Group\(\s*[\"`]([^\"`]*)[\"`]\s*(,.*)?\)$", text(item), re.S):
            name = f"{m[1]}@{ref.line}:{at}"
            out.prefixes[name] = join_path(out.prefixes.get(m[1], ""), m[2])
            out.wires.append({"kind": "group", "line": ref.line, "on": name, "parent": m[1]})
            ref.args = [*(ref.args or [""] * min(len(items), 8))]
            ref.args[at] = name


def _go_chain(chain: str, recv: str) -> tuple[str, list[str], list[str]]:
    """(variable at the start, prefixes of the groups in between, names of the middleware in between)."""
    if ".Group(" not in chain and ".Use(" not in chain and ".With(" not in chain:
        return recv, [], []
    m = re.match(r"\s*(\w+(?:\.\w+)*?)\.(?:Group|Use|With)\(", chain)
    if not m:
        return recv, [], []
    prefixes, names = [], []
    for step in re.finditer(r"\.(Group|Use|With)\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)", chain):
        parts = [x.strip() for x in re.split(r",(?![^(]*\))", step[2]) if x.strip()]
        if step[1] == "Group" and parts and parts[0][:1] in ('"', "`"):
            prefixes.append(parts.pop(0).strip('"`'))
        names += [x for x in (wiring.name_of(p) for p in parts) if x]
    return m[1], prefixes, names


_GO_ROUTER = r"(?:gin\.(?:RouterGroup|Engine|IRouter|IRoutes)|chi\.(?:Router|Mux)|echo\.(?:Echo|Group)|fiber\.(?:App|Router|Group)|mux\.Router|Router(?:Group)?)"


def _go_router(out: ParsedFile, args, text, base: str, grouped: bool, upper: bool) -> bool:  # noqa: ANN001
    """Whether a value takes routes. ``cache.Get("", load)`` and ``client.Post("/x", body)`` look the same as a route."""
    if grouped or upper or base in out.prefixes or any(w["kind"] == "group" and w["on"] == base for w in out.wires):
        return True
    if re.search(r"(?:client|cache|store|request|resty)$", base, re.I):
        return False
    node = args.parent
    for _ in range(60):
        node = node.parent if node is not None else None
        if node is None:
            break
        if node.type in ("function_declaration", "method_declaration", "func_literal"):
            head = _short(node.child_by_field_name("parameters"), text, 600)
            if re.search(rf"\b{re.escape(base)}\b[\w\s,]*\s\*?{_GO_ROUTER}\b", head) or re.search(rf"\b{re.escape(base)}\s*:?=\s*(?:gin\.(?:New|Default)|echo\.New|chi\.New\w+|fiber\.New|mux\.NewRouter)\(", _short(node, text, 4000)):
                return True
    return _ROUTER.search(base) is not None and base not in ("http", "h")


def _laravel(out: ParsedFile, ref: CallRef, args, items: list, text, last: str) -> bool:  # noqa: ANN001
    name, arg0, low = ref.name, ref.arg0, ref.name.lower()
    if name in ("bind", "singleton", "scoped") and len(items) == 2 and len(pair := re.findall(r"(\w+)::class", _short(args, text, 300))) == 2:
        out.bindings[pair[0]] = pair[1]
        return True
    if not re.match(r"Route\b|\$router\b", ref.receiver) or not items or low not in VERBS | {"any", "match", "resource", "apiresource", "view"}:
        return False
    part = lambda n, *names: next((_short(x, text, 400) for f in names if (x := n.child_by_field_name(f)) is not None), "")  # noqa: E731
    heads = [f"{part(node, 'object', 'scope')}|{text(node.child_by_field_name('arguments'))[:200]}" for n, node in _ancestors(args, lambda n: part(n, "name")) if n == "group"]
    prefixes, controller = [], ""
    for head in [*heads, ref.receiver]:
        prefixes += re.findall(r"\bprefix\(\s*[\"']([^\"']+)", head) or re.findall(r"[\"']prefix[\"']\s*=>\s*[\"']([^\"']+)", head)
        if m := re.search(r"\bcontroller\(\s*\\?(?:\w+\\)*(\w+)::class", head):
            controller = m[1]
    if m := re.search(r"(\w+)::class\s*,\s*['\"](\w+)", last):
        handler = f"{m[1]}.{m[2]}"
    elif m := re.match(r"['\"](?:\w+\\)*(\w+)@(\w+)['\"]$", last):
        handler = f"{m[1]}.{m[2]}"
    elif m := re.search(r"(\w+)::class$", last):
        handler = f"{m[1]}.__invoke"
    else:
        handler = f"{controller}.{last[1:-1]}" if controller and re.match(r"['\"]\w+['\"]$", last) else ""
    host = next((m[1] for head in [*heads, ref.receiver] if (m := re.search(r"\bdomain\(\s*[\"']([^\"']+)", head))), "")
    add = lambda method, path, h: out.endpoints.append(EndpointRef(method, join_path(*prefixes, path), ref.line, h, "Laravel", "", None, host))  # noqa: E731
    if low in ("resource", "apiresource"):
        kind = re.search(r"(\w+)::class", _short(args, text, 300)) or re.match(r"[\"'](?:\w+\\+)*(\w+)[\"']$", _short(items[1], text) if len(items) > 1 else "")
        options = _short(items[2], text, 600) if len(items) > 2 else ""
        chain = _short(args.parent.parent, text)[-200:] if args.parent.parent is not None else ""
        limits = {k: set(re.findall(r"['\"](\w+)['\"]", m[1])) if (m := re.search(rf"->{k}\(([^)]*)\)", chain) or re.search(rf"['\"]{k}['\"]\s*=>\s*(\[[^\]]*\]|['\"]\w+['\"])", options)) else set() for k in ("only", "except")}
        one = "{" + re.split(r"[/.]", arg0)[-1].removesuffix("s") + "}"
        for method, tail, action in _RESOURCE:
            if low == "apiresource" and action in ("create", "edit") or limits["only"] and action not in limits["only"] or action in limits["except"]:
                continue
            add(method, arg0 + tail.replace("{id}", one), f"{kind[1]}.{action}" if kind else "")
    elif low == "match":
        path = re.search(r"['\"]([^'\"]*)['\"]", _short(items[1], text)) if len(items) > 1 else None
        for method in re.findall(r"['\"](\w+)['\"]", _short(items[0], text)):
            add(method.upper(), path[1] if path else "", handler)
    else:
        add({"any": "ANY", "view": "GET"}.get(low, low.upper()), arg0, handler)
    return True


def _aspnet(out: ParsedFile, ref: CallRef, args, items: list, text, handler: str) -> bool:  # noqa: ANN001
    name = ref.name
    if name == "MapGroup" and ref.arg0 and (var := _assigned_to(args.parent, text)):
        _set_prefix(out, var, join_path(out.prefixes.get(ref.receiver, ""), ref.arg0))
        return True
    if re.match(r"Map(Get|Post|Put|Patch|Delete)$", name) and items:
        out.endpoints.append(EndpointRef(name[3:].upper(), ref.arg0, ref.line, handler, "ASP.NET minimal API", ref.receiver, ref.caller))
        return True
    if name.startswith(("Add", "TryAdd")) and (m := re.search(r"Add(?:Scoped|Singleton|Transient)<\s*(\w+)(?:<[^<>]*>)?\s*,\s*(\w+)", _short(args.parent, text, 300))):
        out.bindings[m[1]] = m[2]
        return True
    return False


def _camel(name: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in name.split("/")[-1].split("_"))


def _rails_routes(out: ParsedFile, ref: CallRef, args, items: list, text) -> bool:  # noqa: ANN001
    name, low = ref.name, ref.name.lower()
    if ref.receiver or low not in VERBS | {"resources", "resource", "root", "match"} or not items:
        return False
    whole = _short(args, text, 400)
    target = re.search(r"(?:\bto:|=>)\s*[\"']((?:\w+/)*\w+)#(\w+)", whole) or (re.search(r"[\"']((?:\w+/)*\w+)#(\w+)", whole) if name == "root" else None)
    around = _ancestors(args, lambda n: _short(x, text, 40) if (x := n.child_by_field_name("method")) is not None else "")
    if not any(n == "draw" for n, _ in around) and not target:
        return False
    prefix, inside, member = [], "", ""
    for n, node in around:
        box = text(node.child_by_field_name("arguments"))[:200]
        first = re.match(r"\(?\s*[:\"']/?([\w/\-:]+)", box)
        if n in ("namespace", "scope") and first:
            prefix.append(first[1])
        elif n in ("resources", "resource") and first:
            if inside:
                prefix.append("{" + inside.removesuffix("s") + "_id}")
            prefix.append(first[1])
            inside = first[1]
        elif n in ("member", "collection"):
            member = n
    if on := re.search(r"\bon:\s*:(member|collection)\b", whole):
        member = on[1]
    add = lambda method, path, h: out.endpoints.append(EndpointRef(method, join_path(*prefix, path), ref.line, h, "Rails", "", None))  # noqa: E731
    if low in ("resources", "resource"):
        only, skip = (set(re.findall(r"\w+", m[1])) - {"i"} if (m := re.search(rf"\b{k}:\s*(\[[^\]]*\]|%i\[[^\]]*\]|:\w+)", whole)) else set() for k in ("only", "except"))
        if inside:
            prefix.append("{" + inside.removesuffix("s") + "_id}")
        key = f"{{{m[1]}}}" if (m := re.search(r"\bparam:\s*:(\w+)", whole)) else "{id}"
        for sym in (_short(i, text, 60).lstrip(":") for i in items if i.type == "simple_symbol"):
            for method, tail, action in _RAILS:
                if only and action not in only or action in skip or low == "resource" and action == "index":
                    continue
                add(method, sym + (tail.replace("{id}", key) if low == "resources" else tail.replace("/{id}", "")), f"{_camel(sym if low == 'resources' else sym + 's')}Controller.{action}")
        return True
    path = "" if name == "root" else ref.arg0 or _short(items[0], text).lstrip(":")
    steps = path.strip("/").split("/")
    if target:
        handler = f"{_camel(target[1])}Controller.{target[2]}"
    elif inside and re.match(r"^\w+$", path):
        handler = f"{_camel(inside)}Controller.{path}"
    else:
        handler = f"{_camel(steps[0])}Controller.{steps[1]}" if len(steps) == 2 else ""
    if inside and member != "collection":
        prefix.append("{id}" if member == "member" else "{" + inside.removesuffix("s") + "_id}")
    add("ANY" if low == "match" else "GET" if name == "root" else low.upper(), path, handler)
    return True


def _joined(args, text) -> str:  # noqa: ANN001
    """``BASE + "/orders/" + id`` in the form ``${BASE}/orders/${id}``, or nothing when the first argument is not put together with "+"."""
    first = next((c for c in args.named_children if c.type != "comment"), None) if args is not None else None
    if first is None or first.type not in ("binary_expression", "binary_operator", "additive_expression") or first.end_byte - first.start_byte > 600:
        return ""
    parts, node = [], first
    while node.type in ("binary_expression", "binary_operator", "additive_expression") and len(parts) < 12:
        left, right, sign = node.child_by_field_name("left"), node.child_by_field_name("right"), node.child_by_field_name("operator")
        if left is None or right is None or sign is not None and text(sign) != "+":
            return ""
        parts.append(right)
        node = left
    out = ""
    for part in reversed([*parts, node]):
        said = text(part).strip()
        if m := re.fullmatch(r"""[rbf]?(["'`])(.*)\1""", said, re.S):
            out += m[2]
        else:
            out += "${" + (said if re.fullmatch(r"[\w.$]+", said) else "value") + "}"
    return out if '"' not in out and "\n" not in out else ""


def _http_client(out: ParsedFile, ref: CallRef, args, text) -> None:  # noqa: ANN001
    """A request leaving this code."""
    path, name, low = ref.arg0, ref.name, ref.name.lower()
    if ref.kind == "new" and name in ("WebSocket", "ReconnectingWebSocket", "EventSource"):  # new WebSocket("ws://" + location.host + "/ws")
        whole = _joined(args, text) or path
        if (m := re.match(r"^(?:wss?|https?)://(?:\$\{[^}]*\}|[^/$]+)(/.*)$", whole) or re.match(r"^(?:\$\{[^}]*\})*(/.*)$", whole)) and len(m[1]) > 1:
            out.http_calls.append(HttpCall("GET", norm_path(m[1]), ref.line, ref.caller))
        return
    if low in VERBS and _CLIENT.search(ref.receiver) or _CLIENT_FN.search(name):
        path = _joined(args, text) or path
    if not path or not re.match(r"^(https?://|/|\$\{[^}]+\}/|\{[^}]+\}/)", path):
        return
    method = ""
    if low in VERBS and _CLIENT.search(ref.receiver):
        method = low.upper()
    elif _CLIENT_FN.search(name):
        m = re.search(r"\bmethod[\"']?\s*[:=]\s*[\"'](\w+)", text(args)[:4000])
        method = m[1].upper() if m else "GET"
    if method:
        base = re.match(r"^\$?\{\s*([\w.]+)\s*\}(?=/)", path)
        path = re.sub(r"^\$?\{[^}]+\}(?=/)", "", path)
        out.http_calls.append(HttpCall(method, path if path.startswith("http") else norm_path(path), ref.line, ref.caller, base[1] if base else "", not path.startswith("http") and re.search(r"[\"']https?://(?!localhost)", text(args)[:1000]) is not None))


_PY_ROUTE = re.compile(r"@([\w.]+)\.(get|post|put|patch|delete|head|options|route|websocket|api_route)\(\s*(?:path\s*=\s*)?[\"']([^\"']*)")
_ANNOTATION = re.compile(r"[@\[](Get|Post|Put|Patch|Delete|Request|All|Http(?:Get|Post|Put|Patch|Delete)|GET|POST|PUT|DELETE)(Mapping)?\b(?:\(([^)]*)\))?")
_STR = re.compile(r"[\"'`]([^\"'`]*)[\"'`]")
_MODEL_BASES = {"Base", "Model", "SQLModel", "DeclarativeBase", "ApplicationRecord", "ActiveRecord", "Document", "Eloquent", "BaseEntity"}


_FLAGS = {
    "main_guard": re.compile(r"if\s+__name__\s*==\s*[\"']__main__"),
    "app_instance": re.compile(r"=\s*(?:FastAPI|Flask|Starlette|express|fastify|new Hono|Koa|new Elysia|gin\.Default|gin\.New|echo\.New|chi\.NewRouter)\(|WebApplication\.CreateBuilder|@SpringBootApplication|NestFactory\.create"),
    "react_root": re.compile(r"\b(?:createRoot|hydrateRoot|ReactDOM\.render|createApp|bootstrapApplication|bootstrapModule)\("),
    "desktop": re.compile(r"\bapp\.(?:whenReady\(|on\(\s*[\"']ready[\"'])|\bawait\s+app\.whenReady\b"),
    "native_root": re.compile(r"\bAppRegistry\.registerComponent\(|\bregisterRootComponent\("),
    "listens": re.compile(r"\.listen\(|uvicorn\.run\(|ListenAndServe\(|app\.run\(|app\.Run\("),
}


def annotation_paths(inside: str) -> list[str]:
    """Paths in ``("/a")``, ``(value = {"/a", "/b"}, produces = "text/html")`` or ``({path: "a"})``; never another setting's text."""
    named = re.search(r"\b(?:value|path|template)\s*[:=]\s*(\{[^}]*\}|\[[^\]]*\]|[\"'`][^\"'`]*[\"'`])", inside)
    lead = re.match(r"\s*[\[{]?\s*([\"'`].*)", inside, re.S)
    if named:
        return _STR.findall(named[1])
    return _STR.findall(re.split(r"\w+\s*=", lead[1], maxsplit=1)[0]) if lead else []


def _constant(inside: str) -> bool:
    """Whether an annotation takes its address from a constant or a property: ``(Paths.PETS)``, ``("${api.base}/pets")``."""
    return "${" in inside or re.match(r"\s*(?:(?:value|path)\s*=\s*)?[A-Za-z_][\w.]*\s*(?:[,+]|$)", inside) is not None


def _annotated_route(out: ParsedFile, s, i: int, d: str, m: re.Match, decorators: list[str]) -> None:  # noqa: ANN001
    """Spring, JAX-RS, NestJS and ASP.NET: the path is split between the class and the method."""
    holder = out.symbols[s.parent] if s.parent is not None else None
    owner = " ".join(holder.meta.get("decorators", [])) if holder else ""
    jax = m[1].isupper()
    if out.language == "typescript" and "@Controller" not in owner or jax and "@Path" not in owner + " ".join(decorators):
        return
    outer = re.search(r"(?:@RequestMapping|@Controller|@Path|[\[,]\s*Route)\(([^)]*)\)", owner)
    method = re.sub("^Http", "", m[1]).upper()
    if method == "REQUEST":
        verb = re.search(r"RequestMethod\.(\w+)", d)
        method = verb[1] if verb else "ANY"
    own = m[3] or ""
    if jax or out.language == "csharp" and not own:
        extra = re.search(r"(?:@Path|[\[,]\s*Route)\(([^)]*)\)", " ".join(decorators))
        own = extra[1] if extra else ""
    prefix = (annotation_paths(outer[1]) or [""])[0] if outer else ""
    if holder:
        area = re.search(r"\bArea\(\s*\"([^\"]+)", owner)
        fill = lambda x: x.replace("[controller]", holder.name.removesuffix("Controller")).replace("[action]", s.name).replace("[area]", area[1] if area else "[area]")  # noqa: E731
        prefix = fill(prefix)
    fw = "JAX-RS" if jax else {"java": "Spring", "kotlin": "Spring", "typescript": "NestJS", "csharp": "ASP.NET"}[out.language]
    for sub in annotation_paths(own) or [""]:
        alone = out.language == "csharp" and sub.startswith(("/", "~/"))  # a leading slash drops the controller's prefix
        sub = fill(sub) if holder and out.language == "csharp" else sub
        path = join_path(sub.lstrip("~")) if alone else join_path(prefix, sub)
        out.endpoints.append(EndpointRef(method, path, s.start_line, s.name, fw, "", i, unsure=_constant(own) or not alone and outer is not None and _constant(outer[1])))


def _code_only(root, src: bytes) -> str:  # noqa: ANN001
    """The source with comments and text blanked out, so that an example in a comment is not taken for code."""
    out, stack, budget = bytearray(src), [(root, 0)], 300_000
    while stack and (budget := budget - 1) > 0:
        n, depth = stack.pop()
        if "string" in n.type and b"__main__" in src[n.start_byte: min(n.end_byte, n.start_byte + 12)]:
            continue
        if "comment" in n.type or "string" in n.type and "interpol" not in n.type:
            out[n.start_byte: n.end_byte] = re.sub(rb"[^\r\n]", b" ", src[n.start_byte: n.end_byte])
        elif depth < 200 and n.named_child_count:
            stack.extend((c, depth + 1) for c in (n.children[:1500] if n.type == "ERROR" else n.named_children))
    return "\n".join(scannable(bytes(out)))


def _find_flags(out: ParsedFile, src: bytes, decoded: str, root) -> None:  # noqa: ANN001
    hits = [name for name, rx in _FLAGS.items() if rx.search(decoded)] if out.calls else []
    code = _code_only(root, src) if hits else ""
    for name in hits:
        if m := _FLAGS[name].search(code):
            out.flags.append(name)
            out.flag_lines[name] = code.count("\n", 0, m.start()) + 1


def finish(out: ParsedFile, src: bytes, root) -> None:  # noqa: ANN001
    lines = scannable(src)
    decoded = "\n".join(lines)
    _find_flags(out, src, decoded, root)
    for h in out.http_calls:  # `${BASE_URL}/x` where BASE_URL is a string in this file
        if h.base and (m := re.search(rf"\b{re.escape(h.base)}\s*(?::\s*\w+\s*)?=\s*[\"'`]([^\"'`]*)[\"'`]", decoded)):
            h.path = m[1].rstrip("/") + h.path if m[1].startswith("http") else join_path(m[1], h.path)
            h.base = ""
    for i, s in enumerate(out.symbols):
        decorators = s.meta.get("decorators", [])
        body = "\n".join(ln for ln in lines[s.start_line - 1: min(s.end_line, s.start_line + MAX_BODY)] if ln) if s.kind not in FUNCTION_KINDS | {"variable", "key", "heading"} else ""
        for d in decorators:
            if out.language == "python" and (m := _PY_ROUTE.match(d)):
                methods = re.findall(r"[\"'](GET|POST|PUT|PATCH|DELETE)[\"']", d.split("methods", 1)[-1]) if m[2] in ("route", "api_route") else [m[2].upper()]
                fw = "Flask" if m[2] == "route" else "FastAPI"
                for method in methods or ["GET"]:
                    host = re.search(r"\b(?:subdomain|host)\s*=\s*[\"']([^\"']+)", d)
                    out.endpoints.append(EndpointRef(method, m[3], s.start_line, s.name, fw, m[1], i, host[1] if host else ""))
            elif s.kind in FUNCTION_KINDS and out.language in ("java", "typescript", "csharp", "kotlin") and (m := _ANNOTATION.search(d)):
                _annotated_route(out, s, i, d, m, decorators)
            events.on_decorator(out, s, d, i)
        if body and "Repository<" in body or "DbSet<" in body or "Model<" in body:
            _wiring(s, body)
        if body:
            _model(out, s, decorators, body)
    if out.language in ("java", "kotlin") and any(c.kind == "sql" and (c.caller is None or out.symbols[c.caller].kind not in FUNCTION_KINDS) for c in out.calls):
        functions = [(s.start_line, s.end_line, i) for i, s in enumerate(out.symbols) if s.kind in FUNCTION_KINDS and any('"' in d for d in s.meta.get("decorators", ()))]
        for c in out.calls:  # @Query("SELECT ...") belongs to the function below it
            if c.kind == "sql" and (at := next((i for a, b, i in functions if a <= c.line <= b), None)) is not None:
                c.caller = at
    events.finish(out, decoded)
    wiring.finish(out, decoded, root)
    wiring.after_routes(out, lines)
    configuring.finish(out, src, decoded)
    requesters.finish(out, lines)
    stages.finish(out, root)
    if out.language == "rust":
        rust_routes.find(out, src, root)
    if out.language == "csharp" and ("DbSet<" in decoded or "Entity" in decoded):
        _entities(out, decoded)
    if out.language in _MIGRATION and ("Schema::" in decoded or "create_table" in decoded):
        _migrations(out, decoded)
    if out.language in _JS:
        _taken_apart(out, decoded)
        pages.finish(out, decoded, root)
        _js_models(out, decoded)
        if "useClass" in decoded:
            out.bindings |= dict(re.findall(r"\bprovide\s*:\s*[\"']?(\w+)[\"']?\s*,\s*useClass\s*:\s*(\w+)", decoded))
    operations.finish(out, decoded, root)
    if out.language == "xml" and "android.intent.action.MAIN" in decoded:
        pages.android(out, decoded)
    config_links.finish(out, src, root)
    frameworks_more.finish(out, src, root)


_TAKEN = re.compile(r"^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]*\{([^{}()=]{1,800})\}[ \t]*=[ \t]*([\w$]+)[ \t]*;?[ \t]*$", re.M)


def _taken_apart(out: ParsedFile, src: str) -> None:
    """``const { find, save: store } = db``: a later ``store()`` is a call of ``db.save``."""
    known = {a for i in out.imports for a in i.aliases} | {s.name for s in out.symbols if s.parent is None and s.kind == "variable"}
    for m in _TAKEN.finditer(src):
        if m[2] not in known:
            continue
        names = {(b or a): a for a, b in re.findall(r"([\w$]+)(?:\s*:\s*([\w$]+))?\s*(?=,|$)", m[1])}
        line = src.count("\n", 0, m.start()) + 1
        inside = [i for i, s in enumerate(out.symbols) if s.kind in FUNCTION_KINDS and s.start_line <= line <= s.end_line]
        owner = max(inside, key=lambda i: out.symbols[i].start_line, default=None)
        for c in out.calls:
            if c.receiver or c.name not in names or c.kind not in ("call", "new", "event"):
                continue
            around = c.caller
            while around is not None and around != owner and c.name not in out.symbols[around].meta.get("shadows", ()) and not any(re.match(r"\W*([\w$]*)", x)[1] == c.name for x in out.symbols[around].params):
                around = out.symbols[around].parent
            if around == owner:
                c.name, c.receiver, c.via = names[c.name], m[2], "."


_REPOS = re.compile(r"\b(\w+)\s*[?!]?\s*:\s*(?:Repository|Model|EntityRepository|MongoRepository)<(\w+)|\b(?:DbSet|I?\w*Repository)<(\w+)>\s+(\w+)")


def _wiring(s, body: str) -> None:  # noqa: ANN001
    """Which stored type a repository works on."""
    if m := re.search(r"\b\w*Repository<\s*(\w+)", s.signature):
        s.meta["entity"] = m[1]
    if repos := {m[1] or m[4]: m[2] or m[3] for m in _REPOS.finditer(body[:20_000])}:
        s.meta["repos"] = dict(list(repos.items())[:40])


_BRACES = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`[^`]*`|//[^\n]*|/\*.*?\*/|[{}]", re.S)
_NOT_TYPES = {"return", "throw", "new", "package", "import", "else", "case", "goto", "assert", "yield", "await", "static", "final", "private", "public", "protected"}


def _own_level(body: str) -> str:
    """A type's text without what its methods contain, so that their variables are not taken for fields."""
    out, depth, last = [], 0, 0
    for m in _BRACES.finditer(body):
        piece = body[last: m.start()]
        out.append(piece if depth <= 1 else "\n" * piece.count("\n"))
        last = m.end()
        if m[0] == "{":
            depth += 1
        elif m[0] == "}":
            depth = max(0, depth - 1)
            if depth == 1:
                out.append("\n")
        elif depth <= 1 and m[0][:2] not in ("//", "/*"):
            out.append(m[0])
    return "".join(out) + (body[last:] if depth <= 1 else "")


def _own_level_cs(body: str) -> str:
    """The first level of a C# class, where ``{ get; set; }`` still says that a member is a property."""
    return _own_level(re.sub(r"\{\s*get\b[^{}]*\}", "\x01", body)).replace("\x01", "{ get }")


_ENTITY = re.compile(r"\bDbSet<\s*(?:\w+\.)*(\w+)\s*\??>|\bIEntityTypeConfiguration<\s*(?:\w+\.)*(\w+)\s*>|\.Entity<\s*(?:\w+\.)*(\w+)\s*>\s*\(")


def _entities(out: ParsedFile, src: str) -> None:
    """Names that EF Core is told to store, wherever their classes are."""
    if names := sorted({x for m in _ENTITY.finditer(src) for x in m.groups() if x} - {"T", "TEntity"}):
        out.wires.append({"kind": "entity", "line": 1, "names": names[:400]})


def _model(out: ParsedFile, s, decorators: list[str], body: str) -> None:
    lang, meta, is_model = out.language, s.meta, True
    fields: list[dict] = []
    refs: list[str] = []
    table = ""
    if lang == "python" and s.kind == "class":
        body = re.sub(r"\((?:[ \t]*\n)+[ \t]*(?=[\"'\w])", "(", body)  # ForeignKey( with its first argument on the next line
        inner = re.search(r":[^\n]*\n(?:\s*\n)*([ \t]+)\S", body)  # fields stand at the first level; deeper lines belong to methods
        whole, body = body, "\n".join(ln for ln in body.split("\n") if not inner or not ln.startswith(inner[1]) or ln[len(inner[1]): len(inner[1]) + 1] not in (" ", "\t")) if inner else body
        columns = re.findall(r"^\s+(\w+)\s*(?::\s*(?:\w+\.)?Mapped\[(.+?)\]\s*)?(?::[^=\n]+)?=\s*(?:\w+\.)?(mapped_column|Column|Field|relationship|[A-Z]\w*Field|ForeignKey|OneToOneField|ManyToManyField)\((.*)", body, re.M)
        columns += [(n, t, "mapped_column", "") for n, t in re.findall(r"^\s+(\w+)\s*:\s*(?:\w+\.)?Mapped\[(.+?)\]\s*$", body, re.M)]
        tm = re.search(r"__tablename__\s*=\s*[\"'](\w+)", body)
        is_model = bool(tm) or "table=True" in s.signature or any(b.split(".")[-1] in ("Model", "AbstractUser", "AbstractBaseUser") for b in s.bases) and bool(columns)
        if not is_model and not (columns and s.bases and any(c[2] not in ("Field", "relationship") for c in columns)):
            return  # with columns and another base, ``stored`` decides
        table = tm[1] if tm else ""
        for name, typ, ctor, rest in columns:
            if ctor in ("relationship", "ManyToManyField", "OneToOneField") or ctor == "ForeignKey":
                target = re.match(r"[\"']?([\w.]+)", rest)
                target = target[1] if target else re.sub(r".*?([A-Z]\w+).*", r"\1", typ)
                if ctor == "relationship" and not re.match(r"[A-Z]", target):
                    target = (re.findall(r"[A-Z]\w+", typ) or [""])[-1]
                refs.append(target)
            fields.append({"name": name, "type": (typ or re.split(r"[,(]", rest)[0] if ctor in ("Column", "mapped_column") else ctor).strip(") ")})
        refs += re.findall(r"ForeignKey\(\s*[\"']([\w.]+)", whole)
    elif lang == "sql" and s.kind == "table":
        table = s.name
        for ln in body.splitlines()[1:]:
            m = re.match(r"\s+[\"`]?(\w+)[\"`]?\s+(\w+(?:\([^)]*\))?)", ln)
            if m and m[1].upper() not in ("PRIMARY", "FOREIGN", "CONSTRAINT", "UNIQUE", "CHECK", "KEY", "INDEX"):
                fields.append({"name": m[1], "type": m[2]})
        refs += re.findall(r"REFERENCES\s+[\"`]?(\w+)", body, re.I)
    elif lang == "prisma" and s.kind == "model":
        for name, typ in re.findall(r"^\s+(\w+)\s+(\w+)[\[\]?]*", body, re.M):
            fields.append({"name": name, "type": typ})
            if typ[:1].isupper() and typ not in ("Int", "String", "Boolean", "DateTime", "Float", "Json", "Decimal", "BigInt", "Bytes"):
                refs.append(typ)
        table = s.name
    elif any(re.match(r"@(Entity|Document|Table)\b", d) for d in decorators):
        body = _own_level(body)
        if lang == "java":
            found = re.findall(r"^\s+(?:(?:private|protected|public|final|transient|volatile)\s+)*([\w.]+(?:<[^;=(){}\n]*>)?(?:\[\])?)\s+(\w+)\s*(?:;|=(?!=))", body, re.M)
            fields = [{"name": b, "type": a} for a, b in found if a not in _NOT_TYPES]
        elif lang == "kotlin":
            fields = [{"name": a, "type": b} for a, b in re.findall(r"\b(?:val|var)\s+(\w+)\s*:\s*([\w.]+(?:<[\w.<>, ]*>)?\??)", body)]
        else:
            fields = [{"name": a, "type": b} for a, b in re.findall(r"^\s+(?:(?:public|private|protected|readonly|declare)\s+)*(\w+)[?!]?\s*:\s*([\w.<>\[\]]+)", body, re.M)]
        refs += re.findall(r"@(?:ManyToOne|OneToMany|OneToOne|ManyToMany)[^\n]*?(?:=>\s*(\w+))", body)
        if lang == "java":
            refs += re.findall(r"@(?:ManyToOne|OneToOne|OneToMany|ManyToMany)(?:\((?:[^()]|\([^()]*\))*\))?\s+(?:@\w+(?:\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?\s+)*(?:(?:private|protected|public|final)\s+)*(?:\w+<)?(\w+)", body)
        named = next((m for d in decorators if (m := re.match(r"@(?:Entity|Table|Document)\b.*?(?:\btableName\s*=\s*|\b(?:name|collection)\s*[=:]\s*|\(\s*)[\"'](\w+)[\"']", d))), None)
        table = named[1] if named else s.name
    elif lang == "go" and s.kind == "struct" and re.search(r"`[^`]*\b(gorm|db|bun):|^\s*(?:gorm|bun)\.(?:Base)?Model\b", body, re.M):
        fields = [{"name": a, "type": b} for a, b in re.findall(r"^\s+(\w+)[ \t]+([\w.*\[\]]+)[ \t]*(?:`|//|$)", body, re.M)]
        refs += [m[1] for f in fields if (m := re.fullmatch(r"(?:\[\])?\*?(?:\w+\.)?([A-Z]\w*)", f["type"])) and f["type"] != "gorm.Model"]
        table = s.name
    elif lang == "csharp" and s.kind in ("class", "record"):  # an entity of EF Core is an ordinary class; ``stored`` decides
        found = re.findall(r"^\s*public\s+(?:(?:virtual|required|override|new)\s+)*([\w.]+(?:<[\w.<>, ]*>)?(?:\[\])?\??)\s+(\w+)\s*\{\s*get\b", _own_level_cs(body), re.M)
        if not found:
            return
        fields = [{"name": b, "type": a} for a, b in found]
        refs += [t for a, _ in found for t in re.findall(r"[A-Z]\w*", a)[-1:]]
        is_model = False
    elif lang == "ruby" and s.kind == "class" and any(b.split("::")[-1] in ("ApplicationRecord", "Base") for b in s.bases):
        refs += [r.title().replace("_", "") for r in re.findall(r"belongs_to\s+:(\w+)", body)]
        refs += [r.title().replace("_", "").removesuffix("s") for r in re.findall(r"has_(?:many|one)\s+:(\w+)", body)]
        table = s.name
    elif lang == "php" and s.kind == "class" and {"Model", "Authenticatable", "Pivot"} & {b.split("\\")[-1] for b in s.bases}:
        refs += re.findall(r"(?:hasMany|belongsTo|hasOne|belongsToMany)\((\w+)::class", body)
        table = s.name
    else:
        return
    fields = list({f["name"]: f for f in reversed(fields)}.values())[::-1]
    found = {"table": table or s.name, "fields": fields[:60], "refs": [r for r in dict.fromkeys(refs) if r and r != s.name]}
    meta.update({"model": True} | found if is_model else {"stored": found})


_MIGRATION = {"php": re.compile(r"\bSchema::(?:connection\([^()\n]*\)->)?create\(\s*[\"']([\w.]+)[\"']"), "ruby": re.compile(r"^[ \t]*create_table[ (]+[:\"']([\w.]+)", re.M)}
_NOT_COLUMNS = {"index", "unique", "primary", "foreign", "dropColumn", "fullText", "spatialIndex", "engine", "charset", "collation", "comment", "constrained", "references", "check_constraint", "foreign_key"}
_SHORT = {"timestamps": ("created_at", "updated_at"), "timestampsTz": ("created_at", "updated_at"), "softDeletes": ("deleted_at",), "softDeletesTz": ("deleted_at",), "rememberToken": ("remember_token",)}  # Laravel's names for columns that are not written out


def _migrations(out: ParsedFile, src: str) -> None:
    """Tables that a migration of Laravel or Rails creates. The class of a model names no columns there; the migration does."""
    found = list(_MIGRATION[out.language].finditer(src))
    for k, m in enumerate(found):
        rest = src[m.start(): found[k + 1].start() if k + 1 < len(found) else len(src)][:20_000]
        if end := re.search(r"^[ \t]*\}\s*\)\s*;" if out.language == "php" else r"^[ \t]*end\b", rest, re.M):
            rest = rest[: end.end()]
        if out.language == "php":
            columns = [(c, t) for t, n in re.findall(r"\$\w+->(\w+)\(\s*(?:[\"'](\w+)[\"'])?", rest) if t not in _NOT_COLUMNS for c in ([n] if n else _SHORT.get(t, (t,)))]
            refs = re.findall(r"->on\(\s*[\"'](\w+)", rest) + re.findall(r"->constrained\(\s*[\"'](\w+)", rest)
        else:
            columns = [(n, t) for t, n in re.findall(r"^\s*t\.(\w+)[ (]+[:\"'](\w+)", rest, re.M) if t not in _NOT_COLUMNS]
            refs = []
        line = src.count("\n", 0, m.start()) + 1 + (rest[: m.start(1) - m.start()].count("\n") if out.language == "ruby" else 0)
        out.symbols.append(Symbol(m[1], "table", line, line + rest.count("\n"), signature=src[m.start(): src.find("\n", m.end())].strip()[:200], name_line=line,
                                  meta={"model": True, "table": m[1], "fields": [{"name": n, "type": t} for n, t in dict(columns).items()][:60], "refs": [r for r in dict.fromkeys(refs) if r != m[1]]}))


_JS_MODEL = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*(?::[^=\n]{1,200})?=\s*(?:[\w.]+\s*\|\|\s*)?(?:(?:\w+\.)*mongoose\.model(?:<[^>\n]*>)?\(\s*[\"'](\w+)[\"']\s*,|model(?:<[^>\n]*>)?\(\s*[\"'](\w+)[\"']\s*,\s*\w*[sS]chema"
                       r"|(?:sequelize|db|connection|database)\.define(?:<[^>\n]*>)?\(\s*[\"'](\w+)[\"']\s*,\s*\{|(?:pgTable|mysqlTable|sqliteTable)\(\s*[\"'](\w+)[\"']\s*,)")


_DEFINED = re.compile(r"^[ \t]*(?:return[ \t]+)?(?:\w+\.)*(?:sequelize|db|connection|database)\.define\(\s*[\"'](\w+)[\"']\s*,\s*\{", re.M)
_EXPORTED = re.compile(r"^(?:module\.exports\s*=|exports\.\w+\s*=|export\s+default|return)?\s*(?:mongoose\.)?model(?:<[^>\n]*>)?\(\s*[\"'](\w+)[\"']\s*,\s*(\w+)", re.M)
_TOGETHER = re.compile(r"^[ \t]*(?:\w+\.)*(\w+)\.(hasMany|hasOne|belongsTo|belongsToMany)\(\s*(?:\w+\.)*(\w+)\s*[,)]", re.M)


def _js_models(out: ParsedFile, src: str) -> None:
    """Models of Mongoose, Sequelize and Drizzle: a variable that is set to the result of defining one, or a definition by name."""
    for m in _EXPORTED.finditer(src):  # module.exports = mongoose.model("Course", CourseSchema)
        line = src.count("\n", 0, m.start()) + 1
        schema = next((s for s in out.symbols if s.kind == "variable" and s.name == m[2]), None)
        if schema is None or any(s.name == m[1] and s.meta.get("model") for s in out.symbols):
            continue
        body = "\n".join(src.split("\n")[schema.start_line - 1: schema.end_line])
        fields = [{"name": a, "type": b} for a, b in re.findall(r"^\s+(\w+)\s*:\s*(?:\[?\{[^{}]*?\btype\s*:\s*)?\[?(?:mongoose\.)?(?:Schema\.)?(?:Types\.)?(String|Number|Date|Boolean|ObjectId|Buffer|Map|Mixed|Decimal128)\b", body, re.M)]
        refs = re.findall(r"\bref\s*:\s*[\"'](\w+)[\"']", body)
        out.symbols.append(Symbol(m[1], "model", schema.start_line, schema.end_line, signature=m[0].strip()[:120], exported=True, name_line=line, meta={"model": True, "table": m[1], "fields": fields[:60], "refs": [r for r in dict.fromkeys(refs) if r != m[1]]}))
        out.default_export = out.default_export or m[1]
    if "sequelize" in src.lower():
        for m in _DEFINED.finditer(src):  # sequelize.define("user", {...}) with the result thrown away
            first, end, depth = src.count("\n", 0, m.start()) + 1, m.end(), 1
            while depth and end < len(src):
                depth += {"{": 1, "}": -1}.get(src[end], 0)
                end += 1
            body = src[m.end(): end]
            fields = [{"name": a, "type": b} for a, b in re.findall(r"^\s+(\w+)\s*:\s*(?:\{[^{}]*?\btype\s*:\s*)?(?:DataTypes|Sequelize)\.(\w+)", body, re.M)]
            out.symbols.append(Symbol(m[1], "model", first, src.count("\n", 0, end) + 1, signature=m[0].strip()[:120], exported=True, name_line=first, meta={"model": True, "table": m[1], "fields": fields[:60], "refs": []}))
        for m in _TOGETHER.finditer(src):
            out.wires.append({"kind": "together", "line": src.count("\n", 0, m.start(1)) + 1, "a": m[1], "b": m[3], "how": m[2]})
    for m in _JS_MODEL.finditer(src):
        line = src.count("\n", 0, m.start()) + 1
        for s in out.symbols:
            if s.kind in ("variable", "function") and s.name == m[1] and s.start_line <= line <= s.end_line:
                s.kind = "variable"  # a table with a callback for its indexes looks like a function
                s.meta.update(model=True, table=next(g for g in m.groups()[1:] if g), fields=[], refs=re.findall(r"references\(\(\)\s*=>\s*(\w+)", src[m.end(): m.end() + 2000]))


# Libraries that mean "this code talks to something outside the repository".
EXTERNAL_SERVICES: dict[str, tuple[str, str]] = {
    "stripe": ("Stripe", "payments"), "boto3": ("AWS", "cloud"), "@aws-sdk": ("AWS", "cloud"), "aws-sdk": ("AWS", "cloud"),
    "google.cloud": ("Google Cloud", "cloud"), "@google-cloud": ("Google Cloud", "cloud"), "azure": ("Azure", "cloud"),
    "openai": ("OpenAI", "AI"), "anthropic": ("Anthropic", "AI"), "@anthropic-ai": ("Anthropic", "AI"),
    "redis": ("Redis", "cache"), "ioredis": ("Redis", "cache"), "psycopg": ("PostgreSQL", "database"), "psycopg2": ("PostgreSQL", "database"),
    "asyncpg": ("PostgreSQL", "database"), "pg": ("PostgreSQL", "database"), "postgres": ("PostgreSQL", "database"),
    "github.com/lib/pq": ("PostgreSQL", "database"), "github.com/jackc/pgx": ("PostgreSQL", "database"),
    "mysql": ("MySQL", "database"), "mysql2": ("MySQL", "database"), "pymysql": ("MySQL", "database"), "sqlite3": ("SQLite", "database"),
    "better-sqlite3": ("SQLite", "database"), "mongoose": ("MongoDB", "database"), "mongodb": ("MongoDB", "database"),
    "pymongo": ("MongoDB", "database"), "elasticsearch": ("Elasticsearch", "search"), "kafka": ("Kafka", "messaging"),
    "kafkajs": ("Kafka", "messaging"), "pika": ("RabbitMQ", "messaging"), "amqplib": ("RabbitMQ", "messaging"),
    "github.com/redis/go-redis": ("Redis", "cache"), "github.com/go-redis/redis": ("Redis", "cache"), "StackExchange.Redis": ("Redis", "cache"),
    "org.springframework.data.redis": ("Redis", "cache"), "redis.clients.jedis": ("Redis", "cache"), "aioredis": ("Redis", "cache"),
    "pymemcache": ("Memcached", "cache"), "memcached": ("Memcached", "cache"), "org.springframework.kafka": ("Kafka", "messaging"), "Confluent.Kafka": ("Kafka", "messaging"),
    "github.com/segmentio/kafka-go": ("Kafka", "messaging"), "confluent_kafka": ("Kafka", "messaging"), "aiokafka": ("Kafka", "messaging"),
    "org.springframework.amqp": ("RabbitMQ", "messaging"), "RabbitMQ.Client": ("RabbitMQ", "messaging"), "github.com/rabbitmq/amqp091-go": ("RabbitMQ", "messaging"),
    "nats": ("NATS", "messaging"), "github.com/nats-io/nats.go": ("NATS", "messaging"), "sidekiq": ("Sidekiq", "queue"), "rq": ("RQ", "queue"), "dramatiq": ("Dramatiq", "queue"),
    "bull": ("Bull", "queue"), "@nestjs/bull": ("Bull", "queue"), "@nestjs/bullmq": ("BullMQ", "queue"), "Npgsql": ("PostgreSQL", "database"), "MongoDB.Driver": ("MongoDB", "database"),
    "go.mongodb.org/mongo-driver": ("MongoDB", "database"), "com.stripe": ("Stripe", "payments"), "github.com/stripe/stripe-go": ("Stripe", "payments"),
    "github.com/aws/aws-sdk-go": ("AWS", "cloud"), "github.com/aws/aws-sdk-go-v2": ("AWS", "cloud"), "software.amazon.awssdk": ("AWS", "cloud"), "com.amazonaws": ("AWS", "cloud"),
    "celery": ("Celery", "queue"), "bullmq": ("BullMQ", "queue"), "twilio": ("Twilio", "messaging"), "sendgrid": ("SendGrid", "email"),
    "@sendgrid": ("SendGrid", "email"), "smtplib": ("SMTP", "email"), "nodemailer": ("SMTP", "email"), "firebase": ("Firebase", "cloud"),
    "firebase-admin": ("Firebase", "cloud"), "@supabase": ("Supabase", "cloud"), "sentry_sdk": ("Sentry", "monitoring"),
    "@sentry": ("Sentry", "monitoring"),
}


@lru_cache(maxsize=20_000)
def external_service(module: str) -> tuple[str, str] | None:
    m = module.strip("./")
    for key, val in EXTERNAL_SERVICES.items():
        if m == key or m.startswith((key + "/", key + ".")):
            return val
    return None

"""What frameworks connect without a call: middleware in front of handlers, queues and events, settings.

This part looks at one file while it is parsed and writes down what the source states, as entries of
``ParsedFile.wires``. ``connecting`` turns them into relationships once all files are known.

| ``kind`` | Other keys |
| --- | --- |
| ``guard`` | ``names`` in running order, ``scope`` (route, handler, class, router, mount, app; lines for a block), ``on`` (router variable or class), ``path`` (prefix it applies to), ``symbol`` (handler or class), ``only`` / ``skip`` (actions), ``how`` |
| ``alias`` | ``name`` that stands for the class ``target`` |

All entries have a ``line``.
"""

from __future__ import annotations

import re

from .model import FUNCTION_KINDS, CallRef, ParsedFile

_JS = {"javascript", "jsx", "typescript", "tsx"}
_NAME = re.compile(r"^(?:new\s+|&|await\s+)?\\?((?:[\w$]+(?:\.|::|\\))*[\w$]+)\s*(?:<[\w., ]*>)?\s*(?:$|\(|::class|\.class)")
_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "any", "all", "handle", "handlefunc"}
_APPS = re.compile(r"^(?:app|application|server|fastify|e|r|engine|router)$", re.I)
# Decorators that say something about a function but do not run in front of it.
_NOT_GUARDS = {"staticmethod", "classmethod", "property", "abstractmethod", "override", "overload", "wraps", "cached_property", "final", "deprecated", "dataclass", "receiver", "shared_task", "task",
               "command", "group", "option", "argument", "fixture", "parametrize", "action", "schema", "extend_schema", "swagger_auto_schema", "doc", "response_model", "errorhandler", "context_processor", "cli", "test",
               "before_request", "after_request", "teardown_request", "register", "display", "csrf_exempt", "xframe_options_exempt", "login_exempt", "app_errorhandler"}


_LETS_THROUGH = re.compile(r"(?:_exempt|_not_required|AllowAnonymous|PermitAll|allow_anonymous)$", re.I)  # these take a guard away


def short(n, text, limit: int = 200) -> str:  # noqa: ANN001
    return text(n)[:limit] if n.end_byte - n.start_byte < 20_000 else ""


def name_of(raw: str) -> str:
    """``requireRole('admin')`` -> requireRole. Empty for functions written in place, text and objects."""
    m = _NAME.match(raw.strip())
    return "" if not m or m[1] in ("function", "async", "func") else re.sub(r"\\|::", ".", m[1])


def unwrapped(view: str) -> tuple[list[str], str]:
    """``login_required(views.edit)`` -> what stands around a view, and the view."""
    around = []
    while (m := re.match(r"^([\w.]+)\((.*?),?\s*\)$", view, re.S)) and not m[1].endswith(("include", "as_view")):
        around.append(m[1])
        view = m[2].strip()
    return around, view


def _names(nodes, text) -> list[str]:  # noqa: ANN001
    out = []
    for n in nodes:
        if n.type in ("array", "list", "argument", "value_argument") and n.named_child_count:
            out += _names(n.named_children, text)
        elif n.type not in ("comment", "string", "template_string", "interpreted_string_literal", "object", "arrow_function", "function_expression", "func_literal", "closure_expression"):
            out.append(name_of(short(n, text)))
    return [x for x in out if x]


def _guard(out: ParsedFile, line: int, names: list[str], scope: str, how: str, **more: object) -> None:
    if names := [n[:120] for n in names if n and not _LETS_THROUGH.search(n)][:20]:
        out.wires.append({"kind": "guard", "line": line, "names": names, "scope": scope, "how": how} | {k: v for k, v in more.items() if v or v == 0})


def on_call(out: ParsedFile, ref: CallRef, args, items: list, text, lang: str) -> None:  # noqa: ANN001
    """Called for every call with arguments, before anything else looks at it."""
    name = ref.name
    if lang in _JS:
        _js(out, ref, args, items, text)
    elif lang == "python":
        if name in ("APIRouter", "FastAPI", "include_router", "add_middleware", "Starlette", "add_api_route"):
            _fastapi(out, ref, args, items, text)
        elif name in ("before_request", "before_app_request") and ref.receiver and items:  # app.before_request(load_user)
            _guard(out, ref.line, _names(items[:1], text), "app" if name == "before_app_request" else "router", "before_request", on=ref.receiver, **_inside(args))
        elif name in ("path", "re_path", "url") and not ref.receiver and len(items) >= 2:  # path("x/", login_required(view))
            around, view = unwrapped(short(items[1], text, 300))
            _guard(out, ref.line, around, "route", "wrapped around the view", handler=view.split(".as_view(")[0])
    elif lang == "go":
        if name == "Use" and items:
            _guard(out, ref.line, _names(items, text), "router", "middleware", on=ref.receiver, **_go_block(args, ref.receiver, text))
        elif name == "Group" and len(items) > 1 and ref.arg0 is not None:
            _guard(out, ref.line, _names(items[1:], text), "router", "middleware", on=_target(args, text), **_go_block(args, _target(args, text), text))
        elif name.lower() in _VERBS and ref.arg0.startswith("/") and len(items) > 2:
            rest = _names(items[1:], text)
            echo = any("echo" in i.module for i in out.imports)  # echo names the handler first
            _guard(out, ref.line, rest[1:] if echo else rest[:-1] if len(rest) == len(items) - 1 else rest, "route", "middleware")
    elif lang == "php" and name == "group" and items and (m := re.search(r"['\"]middleware['\"]\s*=>\s*(\[[^\]]*\]|[^,\]]+)", short(items[0], text, 800))):  # Route::group(['middleware' => 'auth'], ...)
        node = args.parent
        while node is not None and "statement" not in node.type and node.parent is not None:
            node = node.parent
        _guard(out, ref.line, _php_names(m[1]), "lines", "middleware", first=node.start_point[0] + 1, last=node.end_point[0] + 1)
    elif lang == "php" and ref.receiver == "$middleware" and name in ("append", "prepend", "use", "web", "api", "appendToGroup", "prependToGroup", "group"):  # bootstrap/app.php
        whole = short(args, text, 1500)
        group = name if name in ("web", "api") else ref.arg0 if "roup" in name else ""
        names = [x for x in _php_names(re.sub(r"\b(?:remove|replace)\s*:\s*\[[^\]]*\]", "", whole)) if x != group]
        _guard(out, ref.line, names, "group" if group else "app", "middleware", on=group)
    elif lang == "php" and name in ("middleware", "withoutMiddleware", "alias", "aliasMiddleware"):
        _laravel(out, ref, args, items, text)
    elif lang == "ruby" and not ref.receiver and name in ("before_action", "before_filter", "prepend_before_action", "around_action", "skip_before_action"):
        whole = short(args, text, 600)
        some = lambda key: re.findall(r"\w+", m[1]) if (m := re.search(rf"\b{key}:\s*(\[[^\]]*\]|%i\[[^\]]*\]|:\w+)", whole)) else []  # noqa: E731
        only, skip = ([x for x in some(k) if x != "i"] for k in ("only", "except"))
        names = [x[1] for x in re.finditer(r"(?:^|,)\s*:(\w+[!?]?)(?=\s*(?:,|$|\)))", whole.strip("()"))]
        _guard(out, ref.line, names, "class", "skipped" if name.startswith("skip") else name, symbol=ref.caller, only=only, skip=skip)
    elif lang == "csharp" and name.startswith("Use") and re.match(r"^(app|application|builder)$", ref.receiver):
        kind = re.match(r"UseMiddleware<\s*([\w.]+)", short(args.parent, text, 200).split(".", 1)[-1]) if name == "UseMiddleware" else None
        if name in ("UseAuthentication", "UseAuthorization", "UseCors", "UseRateLimiter", "UseHttpsRedirection", "UseSession", "UseAntiforgery") or kind:
            _guard(out, ref.line, [kind[1] if kind else name], "app", "pipeline")
    elif lang in ("java", "kotlin") and name == "addInterceptor" and items:
        chain = short(args.parent.parent.parent, text, 600) if args.parent.parent is not None and args.parent.parent.parent is not None else ""
        m = re.search(r"addPathPatterns\(\s*\"([^\"]*)", chain)
        _guard(out, ref.line, _names(items[:1], text), "app", "interceptor", path=m[1].split("*")[0] if m else "")


def _inside(args) -> dict[str, int]:  # noqa: ANN001
    """The lines of the function that a registration stands in. Routes elsewhere can belong to another router with this name."""
    node = args.parent
    for _ in range(60):
        if node is None:
            break
        if node.type in ("func_literal", "function_declaration", "method_declaration", "arrow_function", "function_expression", "method_definition", "function_definition"):
            return {"first": node.start_point[0] + 1, "last": node.end_point[0] + 1}
        node = node.parent
    return {}


def _go_block(args, var: str, text) -> dict[str, int]:  # noqa: ANN001
    """The lines in which a router variable of Go means this router: the block that declares it. Another block can use the name again."""
    node = args.parent
    for _ in range(60):
        if node is None or node.type in ("func_literal", "function_declaration", "method_declaration"):
            break
        if node.type == "block":
            inside = [c for x in node.named_children for c in ([x] if x.type != "statement_list" else x.named_children)]
            if any(c.type == "short_var_declaration" and re.search(rf"\b{re.escape(var)}\b", short(c.child_by_field_name("left"), text)) for c in inside):
                return {"first": node.start_point[0] + 1, "last": node.end_point[0] + 1}
        node = node.parent
    return _inside(args)


def _target(args, text) -> str:  # noqa: ANN001
    from .frameworks import _assigned_to
    return _assigned_to(args.parent, text)


def route_chain(args, text) -> tuple[str, str] | None:  # noqa: ANN001
    """(router, path) when a call belongs to ``router.route("/x").get(a).post(b)``, over any number of lines."""
    node = args.parent
    for _ in range(12):
        member = node.child_by_field_name("function") if node is not None and node.type == "call_expression" else None
        if member is None or member.type != "member_expression":
            return None
        node = member.child_by_field_name("object")
        if text(member.child_by_field_name("property")) == "route":
            m = re.match(r"\(\s*[\"'`]([^\"'`$]*)[\"'`]\s*,?\s*\)", short(args_of, text, 300)) if (args_of := member.parent.child_by_field_name("arguments")) is not None else None
            return (short(node, text, 120), m[1]) if m and member.parent is not args.parent and node.type in ("identifier", "member_expression") else None
    return None


def _js(out: ParsedFile, ref: CallRef, args, items: list, text) -> None:  # noqa: ANN001
    from .frameworks import _ROUTER, _table_of
    name, low = ref.name, ref.name.lower()
    if not items:
        return
    if low in _VERBS and ref.receiver:
        chain = route_chain(args, text)
        if chain and len(items) > 1 or ref.arg0.startswith("/") and len(items) > 2 and _ROUTER.search(ref.receiver):
            _guard(out, ref.line, _names(items[:-1] if chain else items[1:-1], text), "route", "middleware")
    elif name == "use" and _ROUTER.search(ref.receiver):
        if len(items) == 2 and _table_of(ref, args, text) is not None and all(i.type in ("member_expression", "subscript_expression", "identifier") for i in items):
            return  # rows.forEach((r) => router.use(r.path, r.route)) connects routers
        prefix = ref.arg0 if ref.arg0.startswith("/") else ""
        _guard(out, ref.line, _names(items[1:] if prefix else items, text), "router", "middleware", on=ref.receiver, path=prefix, **_inside(args))
    elif name in ("addHook", "useGlobalGuards", "useGlobalInterceptors"):  # Fastify, NestJS
        if name != "addHook" or ref.arg0 in ("onRequest", "preHandler", "preValidation", "preParsing"):
            _guard(out, ref.line, _names(items[1:] if name == "addHook" else items, text), "router" if name == "addHook" else "app", "hook" if name == "addHook" else "global guard", on=ref.receiver if name == "addHook" else "")
    elif name == "forRoutes" and (m := re.search(r"\.apply\(([^()]*)\)", ref.receiver + short(items[0].parent.parent, text, 600))):
        applied = [name_of(x) for x in m[1].split(",")]
        for target in _names(items, text):
            _guard(out, ref.line, applied, "class", "middleware", on=target)
        match = []  # forRoutes({ path: "articles/:slug", method: RequestMethod.PUT }, "tags")
        for item in items:
            raw = short(item, text, 300)
            if item.type == "object" and (path := re.search(r"\bpath\s*:\s*[\"'`]([^\"'`]*)", raw)):
                match.append([(re.search(r"\bmethod\s*:\s*(?:\w+\.)*(\w+)", raw) or ["", "ALL"])[1].upper(), path[1]])
            elif item.type == "string":
                match.append(["ALL", raw[1:-1] if raw[1:-1].endswith("*") else raw[1:-1].rstrip("/") + "/*"])
        if match:
            _guard(out, ref.line, applied, "app", "middleware", match=match[:60])


def _depends(raw: str) -> list[str]:
    m = re.search(r"\bdependencies\s*=\s*\[(.*?)\](?=\s*[,)]|$)", raw, re.S)
    return re.findall(r"\b(?:Depends|Security)\(\s*([\w.]+)", m[1]) if m else []


def _fastapi(out: ParsedFile, ref: CallRef, args, items: list, text) -> None:  # noqa: ANN001
    whole = short(args, text, 2000)
    if ref.name == "add_middleware":
        _guard(out, ref.line, _names(items[:1], text), "app", "middleware")
    elif ref.name == "include_router" and items:
        _guard(out, ref.line, _depends(whole), "mount", "dependency")
    elif ref.name in ("FastAPI", "Starlette"):
        _guard(out, ref.line, re.findall(r"\bMiddleware\(\s*([\w.]+)", whole), "app", "middleware")
        _guard(out, ref.line, _depends(whole), "app", "dependency")
    else:
        _guard(out, ref.line, _depends(whole), "router", "dependency", on=_target(args, text))


def _php_names(raw: str) -> list[str]:
    """Aliases and classes in the order in which they are written: ``['auth', 'throttle:60,1', Staff::class]``."""
    return [(m[1] or "").split(":")[0] or m[2].rsplit("\\", 1)[-1] for m in re.finditer(r"['\"]([\w.\-]+(?::[\w,.\-]+)?)['\"]|([\w\\]+)::class", raw)]


def _laravel(out: ParsedFile, ref: CallRef, args, items: list, text) -> None:  # noqa: ANN001
    whole = short(args, text, 1500)
    names = [x.split(":")[0] for x in re.findall(r"['\"]([\w.]+(?::[\w,.\-]+)?)['\"]", whole)] + [x.rsplit("\\", 1)[-1] for x in re.findall(r"([\w\\]+)::class", whole)]
    if ref.name.startswith("alias"):
        for name, target in re.findall(r"['\"]([\w.]+)['\"]\s*(?:=>|,)\s*([\w\\]+)::class", whole):
            out.wires.append({"kind": "alias", "line": ref.line, "name": name, "target": target.rsplit("\\", 1)[-1]})
        return
    if ref.receiver == "$this":  # in the constructor of a controller
        chain = short(args.parent.parent, text, 400) if args.parent.parent is not None else ""
        some = lambda key: re.findall(r"['\"](\w+)['\"]", m[1]) if (m := re.search(rf"->{key}\(([^)]*)\)", chain)) else []  # noqa: E731
        _guard(out, ref.line, names, "class", "controller middleware", symbol=ref.caller, only=some("only"), skip=some("except"))
        return
    # Route::middleware("auth")->group(function () { ... }) or Route::get(...)->middleware("auth"): it covers every route written in the statement
    node = args.parent
    while node is not None and "statement" not in node.type and node.parent is not None:
        node = node.parent
    if node is not None:
        _guard(out, ref.line, names, "lines", "skipped" if ref.name == "withoutMiddleware" else "middleware", first=node.start_point[0] + 1, last=node.end_point[0] + 1)


_KERNEL_ALL = re.compile(r"\$middleware\s*=\s*\[(.*?)\];", re.S)
_KERNEL_GROUPS = re.compile(r"\$middlewareGroups\s*=\s*\[(.*?)\n\s*\];", re.S)
_ALIASES = re.compile(r"\$(?:routeMiddleware|middlewareAliases)\s*=\s*\[(.*?)\];", re.S)


def _django(out: ParsedFile, root) -> None:  # noqa: ANN001
    """``MIDDLEWARE = [...] + MORE``, ``MIDDLEWARE += (...)``, ``MIDDLEWARE.insert(0, "...")``, in the order in which they run."""
    say = lambda n: n.text.decode("utf-8", "replace") if n is not None else ""  # noqa: E731
    lists: dict[str, list[str]] = {}
    lines: dict[str, int] = {}

    def items(n) -> list[str]:  # noqa: ANN001
        if n is None:
            return []
        if n.type in ("list", "tuple", "parenthesized_expression", "list_splat", "binary_operator"):
            return [x for c in n.named_children for x in items(c)]
        if n.type == "string":
            return [m[1]] if (m := re.fullmatch(r"[rRuUbB]*[\"']([\w.]+)[\"']", say(n))) else []
        if n.type == "conditional_expression" and n.named_children:
            return items(n.named_children[0])
        return lists.get(say(n), []) if n.type == "identifier" else []

    def read(n) -> None:  # noqa: ANN001
        for c in n.named_children:
            c = c.named_children[0] if c.type == "expression_statement" and c.named_children else c
            left = say(c.child_by_field_name("left"))
            if c.type == "assignment" and left.isidentifier() and (left.startswith("MIDDLEWARE") or c.child_by_field_name("right") is not None and c.child_by_field_name("right").type in ("list", "tuple")):
                lists[left], lines[left] = items(c.child_by_field_name("right")), c.start_point[0] + 1
            elif c.type == "augmented_assignment" and left.isidentifier():
                lists[left] = lists.get(left, []) + items(c.child_by_field_name("right"))
                lines.setdefault(left, c.start_point[0] + 1)
            elif c.type == "call" and (m := re.fullmatch(r"(MIDDLEWARE\w*)\.(append|insert|extend|remove)", say(c.child_by_field_name("function")))):
                given, known = items_of(c), lists.setdefault(m[1], [])
                lines.setdefault(m[1], c.start_point[0] + 1)
                if m[2] == "remove":
                    lists[m[1]] = [x for x in known if x not in given]
                elif m[2] == "insert" and re.match(r"\(\s*0\s*,", say(c.child_by_field_name("arguments"))):
                    lists[m[1]] = given + known
                else:
                    known += given
            elif c.type in ("if_statement", "else_clause", "elif_clause", "try_statement", "block"):
                read(c)

    def items_of(call) -> list[str]:  # noqa: ANN001
        return [x for a in call.child_by_field_name("arguments").named_children for x in items(a)]

    read(root)
    for name in ("MIDDLEWARE", "MIDDLEWARE_CLASSES"):
        _guard(out, lines.get(name, 1), lists.get(name, []), "app", "MIDDLEWARE")


def finish(out: ParsedFile, decoded: str, root) -> None:  # noqa: ANN001
    """What is stated by decorators, annotations, base classes and settings."""
    lang = out.language
    for i, s in enumerate(out.symbols):
        marks = s.meta.get("decorators", [])
        if lang == "python":
            _python_marks(out, i, s, marks)
        elif lang in ("typescript", "java", "kotlin", "csharp") and marks:
            scope = "handler" if s.kind in FUNCTION_KINDS else "class"
            for d in marks:
                if lang == "typescript" and (m := re.match(r"@(UseGuards|UseInterceptors)\((.*)\)$", d, re.S)):
                    _guard(out, s.start_line, [name_of(x) for x in re.split(r",\s*(?![^()]*\))", m[2])], scope, "guard" if m[1] == "UseGuards" else "interceptor", symbol=i)
                elif lang in ("java", "kotlin") and (m := re.match(r"@(PreAuthorize|Secured|RolesAllowed)\b", d)):
                    _guard(out, s.start_line, [d.lstrip("@").replace('"', "'")], scope, "annotation", symbol=i, quoted=True)
                elif lang == "csharp" and (m := re.search(r"\[?\b(Authorize)\b(\([^)]*\))?", d)) and "AllowAnonymous" not in d:
                    _guard(out, s.start_line, [m[0].lstrip("[").replace('"', "'")], scope, "attribute", symbol=i, quoted=True)
        if lang in ("java", "kotlin") and s.kind == "class" and any(b in ("OncePerRequestFilter", "GenericFilterBean", "Filter") for b in s.bases) and any("@Component" in d or "@WebFilter" in d for d in marks):
            _guard(out, s.start_line, [s.name], "app", "filter")
        if lang in ("java", "kotlin") and s.kind in FUNCTION_KINDS and "SecurityFilterChain" in s.signature and any("@Bean" in d for d in marks):
            _guard(out, s.start_line, [s.name], "app", "security filter chain", symbol=i)
    if lang == "php" and "$middleware" in decoded:
        at = lambda m: decoded.count("\n", 0, m.start()) + 1  # noqa: E731
        if m := _KERNEL_ALL.search(decoded):
            _guard(out, at(m), _php_names(m[1]), "app", "middleware")
        if m := _KERNEL_GROUPS.search(decoded):
            for g in re.finditer(r"['\"](\w+)['\"]\s*=>\s*\[(.*?)\]", m[1], re.S):
                _guard(out, at(m) + m[0][: m.start(1) - m.start() + g.start()].count("\n"), _php_names(g[2]), "group", "middleware", on=g[1])
    if lang == "python" and "MIDDLEWARE" in decoded:
        _django(out, root)
    elif lang == "php" and "HasMiddleware" in decoded:
        for s in out.symbols:
            if s.name == "middleware" and s.kind in FUNCTION_KINDS and s.parent is not None and "HasMiddleware" in out.symbols[s.parent].bases:
                body = "\n".join(decoded.split("\n")[s.start_line - 1: s.end_line])
                for m in re.finditer(r"new\s+Middleware\(((?:[^()\[\]]|\[[^\]]*\])*)\)|['\"]([\w.]+)(?::[\w,.]+)?['\"]|([\w\\]+)::class", re.sub(r"^.*?\{", "", body, count=1, flags=re.S)):
                    limits = {k: re.findall(r"['\"](\w+)['\"]", x[1]) if (x := re.search(rf"\b{k}\s*:\s*(\[[^\]]*\]|['\"]\w+['\"])", m[1] or "")) else [] for k in ("only", "except")}
                    names = _php_names(re.split(r"\b(?:only|except)\s*:", m[1])[0]) if m[1] else [m[2] or m[3].rsplit("\\", 1)[-1]]
                    _guard(out, s.start_line, names, "class", "controller middleware", symbol=s.parent, only=limits["only"], skip=limits["except"])
    elif lang == "php" and (m := _ALIASES.search(decoded)):
        line = decoded.count("\n", 0, m.start(1)) + 1
        for x in re.finditer(r"['\"]([\w.]+)['\"]\s*=>\s*([\w\\]+)::class", m[1]):
            out.wires.append({"kind": "alias", "line": line + m[1].count("\n", 0, x.start()), "name": x[1], "target": x[2].rsplit("\\", 1)[-1]})
    elif lang == "typescript" and "APP_GUARD" in decoded:
        for m in re.finditer(r"provide:\s*APP_GUARD\s*,\s*useClass:\s*(\w+)", decoded):
            _guard(out, decoded.count("\n", 0, m.start()) + 1, [m[1]], "app", "global guard")


def _python_marks(out: ParsedFile, i: int, s, marks: list[str]) -> None:  # noqa: ANN001
    if s.kind in FUNCTION_KINDS:
        names, around = [], out.symbols[s.parent] if s.parent is not None else None
        where = {"first": around.start_line, "last": around.end_line} if around is not None and around.kind in FUNCTION_KINDS else {}
        for d in marks:
            m = re.match(r"@([\w.]+)", d)
            last = m[1].rsplit(".", 1)[-1] if m else ""
            if last in ("before_request", "before_app_request"):
                _guard(out, s.start_line, [s.name], "app" if last == "before_app_request" else "router", last, on=m[1].rpartition(".")[0], symbol=i, **where)
            elif last == "middleware":
                _guard(out, s.start_line, [s.name], "app", "middleware", symbol=i, **where)
            elif last == "method_decorator" and (inner := re.match(r"@[\w.]+\(\s*([\w.]+)", d)):
                names.append(inner[1])
            elif m and last not in _NOT_GUARDS and last.lower() not in _VERBS | {"route", "websocket", "api_route", "setter", "getter"}:
                names.append(m[1])
            elif found := _depends(d):
                _guard(out, s.start_line, found, "handler", "dependency", symbol=i)
        _guard(out, s.start_line, names, "handler", "decorator", symbol=i)
    elif s.kind == "class":
        for d in marks:
            if m := re.match(r"@method_decorator\(\s*([\w.]+)", d):
                _guard(out, s.start_line, [m[1]], "class", "decorator", symbol=i)
        _guard(out, s.start_line, [b for b in s.bases if re.search(r"(LoginRequired|PermissionRequired|UserPassesTest|AccessRequired|StaffRequired)\w*Mixin$", b)], "class", "mixin", symbol=i)


def after_routes(out: ParsedFile, lines: list[str]) -> None:
    """Dependencies in the parameters of a FastAPI handler, and the permission classes of a Django REST view."""
    if out.language != "python":
        return
    for at, ln in enumerate(lines):  # Keeper = Annotated[str, Depends(get_keeper)]
        if "Annotated[" in ln and (m := re.match(r"(?:type\s+)?(\w+)\s*(?::\s*[\w.]+\s*)?=\s*(?:\w+\.)?Annotated\[", ln)) and (made := re.search(r"\b(?:Depends|Security)\(\s*([\w.]+)", "\n".join(lines[at: at + 6]))):
            out.wires.append({"kind": "annotated", "line": at + 1, "name": m[1], "target": made[1]})
    handlers = {e.symbol for e in out.endpoints if e.symbol is not None}
    for i in handlers:
        if names := re.findall(r":\s*((?:\w+\.)*[A-Z]\w*)\s*(?=[,)=])", out.symbols[i].signature):
            _guard(out, out.symbols[i].name_line, list(dict.fromkeys(names)), "handler", "dependency", symbol=i, annotated=True)  # most are plain types; linking knows
    given: dict[int, list[str]] = {}
    for c in out.calls:
        if c.kind == "depends" and c.caller in handlers:
            given.setdefault(c.caller, []).append(f"{c.receiver}.{c.name}".lstrip("."))
    for i, names in given.items():
        _guard(out, out.symbols[i].name_line, names, "handler", "dependency", symbol=i)
    for i, s in enumerate(out.symbols):
        if s.kind == "class":
            for at in range(s.start_line, min(s.end_line, s.start_line + 60, len(lines))):
                if m := re.match(r"\s+(authentication_classes|permission_classes|throttle_classes)\s*=\s*[\[(](.*)[\])]", lines[at]):
                    _guard(out, at + 1, [name_of(x) for x in re.split(r"[,|&]", m[2]) if x.strip()], "class", m[1].replace("_", " "), symbol=i)

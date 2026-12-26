"""Interfaces that are called by the name of an operation instead of an address: GraphQL, tRPC and gRPC.

They become endpoints whose method is ``QUERY``, ``MUTATION``, ``SUBSCRIPTION`` or ``RPC``. The path is the name of the
operation (``feed``, ``post.byId``, ``/shop.Cart/AddItem``), so requests find them in the same way as web addresses.

``finish`` notes what one file says. ``endpoints`` and ``requests`` run when all files are known.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from typing import TYPE_CHECKING

from .model import FUNCTION_KINDS, HttpCall, ParsedFile, Symbol

if TYPE_CHECKING:
    from .linking import Linker, SymRef

METHODS = {"QUERY", "MUTATION", "SUBSCRIPTION", "RPC"}
_HTTP = {"get", "post", "put", "patch", "delete", "head", "options"}
_JS = {"javascript", "jsx", "typescript", "tsx"}
_ROOTS = {"Query": "QUERY", "Mutation": "MUTATION", "Subscription": "SUBSCRIPTION"}
_ROOT_TYPE = re.compile(r"^[ \t]*(?:extend\s+)?type\s+(Query|Mutation|Subscription)\b[^{}\n]*\{", re.M)
_DOCUMENT = re.compile(r"(?:^|[`\"'\s])(query|mutation|subscription)\b[ \t]*\w*\s*(?:\((?:[^(){}]|\{[^{}]*\})*\)\s*)?(?:@\w+[^{}]*)?\{", re.M)
_FIELD = re.compile(r"\s*(?:#[^\n]*\n\s*)*(?:\w+\s*:\s*)?(\w+)")
_DECORATED = re.compile(r"@(?:\w+\.)?(Query|Mutation|Subscription)(?:Mapping)?\b\s*(?:\((.*)\))?", re.S)
_DGS = re.compile(r"@Dgs(Query|Mutation|Subscription)\b(?:\(\s*(?:field\s*=\s*)?(?:\"(\w+)\"|[\w.]*?(\w+))\s*\))?")
_TRPC_CALLS = {"useQuery": "QUERY", "useSuspenseQuery": "QUERY", "useInfiniteQuery": "QUERY", "useSuspenseInfiniteQuery": "QUERY", "queryOptions": "QUERY", "infiniteQueryOptions": "QUERY", "query": "QUERY", "prefetch": "QUERY", "fetch": "QUERY",
               "prefetchInfinite": "QUERY", "ensureData": "QUERY", "useMutation": "MUTATION", "mutate": "MUTATION", "mutationOptions": "MUTATION", "mutateAsync": "MUTATION",
               "useSubscription": "SUBSCRIPTION", "subscribe": "SUBSCRIPTION", "subscriptionOptions": "SUBSCRIPTION"}

# Which service a file offers, and which it calls, as the code that protoc writes for each language makes people say it.
MADE_BY_PROTOC = re.compile(r"(_pb2(_grpc)?\.pyi?|\.pb\.go|_grpc\.pb\.go|_pb\.(js|d\.ts|ts)|Grpc\.(java|cs)|_pb\.rb|OuterClass\.java|GrpcKt\.kt)$")
SERVES = {
    "python": r"\badd_(\w+?)Servicer_to_server\(|class\s+\w+\([\w.]*?(\w+)Servicer\b", "go": r"\bRegister(\w+?)Server\(", "java": r"\bextends\s+(?:\w+\.)*(\w+?)Grpc\.\w+ImplBase\b", "kotlin": r":\s*(?:\w+\.)*(\w+?)GrpcKt\.\w+CoroutineImplBase\b",
    "csharp": r":\s*(?:\w+\.)*(\w+)\.\1Base\b", "typescript": r"\baddService\(\s*(?:[\w.]*?\b(\w+)\.service\b|(\w+?)Service\b)", "ruby": r"<\s*(?:\w+::)*(\w+)::Service\b", "rust": r"\b(\w+?)Server::(?:new|with_interceptor)\(", "php": r"\bimplements\s+(?:\\?\w+\\)*(\w+)Interface\b"}
ASKS = {
    "python": r"\b(\w+?)Stub\(", "go": r"\bNew(\w+?)Client\(", "java": r"\b(\w+?)Grpc\.new\w*Stub\(", "kotlin": r"\b(\w+?)GrpcKt\.\w+CoroutineStub\(", "csharp": r"\bnew\s+(?:\w+\.)*(\w+)\.\1Client\(",
    "typescript": r"\bnew\s+(?:[\w.]+\.)?(\w+?)(?:Service)?Client\(|\bnew\s+(?:[\w]+\.)+(\w+)\(", "ruby": r"\b(\w+)::Stub\.new\b", "rust": r"\b(\w+?)Client::(?:connect|new|with_interceptor)\(", "php": r"\bnew\s+(?:\\?\w+\\)*(\w+)Client\("}
LIKE = {"javascript": "typescript", "tsx": "typescript", "jsx": "typescript"}
_ABOUT_GRPC = re.compile(r"(?i)grpc|_pb2|connectrpc|tonic|/pb\b|proto")


def rpc(path: str, language: str, text: str) -> list[tuple[str, str, int]]:
    """``(serves or asks, possible name of the service, line)``. Whether such a service exists is decided by its .proto file."""
    language = LIKE.get(language, language)
    if language not in SERVES or MADE_BY_PROTOC.search(path) or not _ABOUT_GRPC.search(text):
        return []
    out = []
    for role, rx in (("serves", SERVES[language]), ("asks", ASKS[language])):
        for m in re.finditer(rx, text):
            line = text.count("\n", 0, m.start()) + 1
            if not re.match(r"\s*(//|#|\*)", text.splitlines()[line - 1]):
                out.append((role, next(g for g in m.groups() if g), line))
    return list(dict.fromkeys(out))[:100]


def _plain(name: str) -> str:
    return name.replace("_", "").lower()


# ---- one file -------------------------------------------------------------------------------------
def _closed(text: str, at: int) -> int:
    """Where the brace that was opened just before ``at`` is closed."""
    depth = 1
    for m in re.compile(r"[{}]").finditer(text, at, min(len(text), at + 60_000)):
        depth += 1 if m[0] == "{" else -1
        if not depth:
            return m.start()
    return min(len(text), at + 60_000)


def _fields(body: str) -> list[tuple[str, int]]:
    """Fields at the first level of a selection or of a type, with where they stand."""
    flat = re.sub(r'"""(?:.*?)"""|"[^"\n]*"|#[^\n]*', lambda m: re.sub(r"[^\n]", " ", m[0]), body, flags=re.S)
    out, depth = [], 0
    for m in re.finditer(r"[{}()]|(?:\w+\s*:\s*)?\b(\w+)\b", flat):
        if m[0] in "{(":
            depth += 1
        elif m[0] in "})":
            depth -= 1
        elif depth == 0 and m[1] and not flat[: m.start()].rstrip().endswith(("...", "@", ":", "[", "!")):
            out.append((m[1], m.start(1)))
    return out[:400]


def sdl(text: str) -> list[tuple[str, str, int]]:
    """(QUERY, field, line) for what a schema offers."""
    out = []
    for m in _ROOT_TYPE.finditer(text):
        end = _closed(text, m.end())
        body = re.sub(r'"""(?:.*?)"""|"[^"\n]*"|#[^\n]*', lambda x: re.sub(r"[^\n]", " ", x[0]), text[m.end(): end], flags=re.S)
        depth, at = 0, 0
        for x in re.finditer(r"[()]|\n|\b(\w+)\s*(?=[(:])", body):  # arguments can be spread over lines
            if x[0] in "()":
                depth += 1 if x[0] == "(" else -1
            elif depth == 0 and x[1]:
                out.append((_ROOTS[m[1]], x[1], text.count("\n", 0, m.end() + x.start(1)) + 1))
            at = x.end()
        del at
    return out[:1500]


def documents(text: str) -> list[tuple[str, str, int, int]]:
    """(QUERY, field, line, start of the document) for what a client asks for."""
    out = []
    for m in _DOCUMENT.finditer(text):
        inside = text[m.end(): _closed(text, m.end())]
        for name, at in _fields(inside):
            out.append((m[1].upper(), name, text.count("\n", 0, m.end() + at) + 1, m.start()))
    return out[:400]


def finish(out: ParsedFile, decoded: str, root) -> None:  # noqa: ANN001
    lang = out.language
    if lang in ("yaml", "json"):
        if re.search(r"^\s*[\"']?(?:openapi|swagger)[\"']?\s*:\s*[\"']?[23]\.", decoded[:4000], re.M):
            _openapi(out, root)
        return
    offers = lambda op, name, line, **more: out.wires.append({"kind": "operation", "op": op, "name": name, "line": line} | more)  # noqa: E731
    if lang == "graphql":
        for op, name, line in sdl(decoded):
            offers(op, name, line, schema=True)
        for op, name, line, _ in documents(decoded):
            out.http_calls.append(HttpCall(op, name, line))
        return
    if ("graphql" in decoded or "gql" in decoded) and re.search(r"[\"'`]", decoded):
        if re.search(r"\btype\s+(?:Query|Mutation|Subscription)\b", decoded) and lang not in ("java", "kotlin", "csharp"):
            for op, name, line in sdl(re.sub(r"(gql|graphql|parse|make_executable_schema)?\(?[`\"']{1,3}(?=\s*(?:extend\s+)?type\b)", lambda m: " " * len(m[0]), decoded)):
                offers(op, name, line, schema=True)
        elif lang in _JS | {"python", "dart", "swift", "kotlin"}:
            _held(out, decoded)
    if lang in _JS and re.search(r"\b(?:Query|Mutation|Subscription)\b", decoded) and re.search(r"(?i)graphql|resolver|apollo|yoga", decoded):
        _resolver_maps(out, root)
    if lang in _JS and "@trpc/server" in " ".join(i.module for i in out.imports) or lang in _JS and re.search(r"\b(?:createTRPCRouter|publicProcedure|protectedProcedure|baseProcedure)\b", decoded):
        _trpc(out, root)
    _marks(out)
    if found := rpc("", lang, decoded):
        out.wires.append({"kind": "grpc", "line": found[0][2], "serves": sorted({n for r, n, _ in found if r == "serves"}), "asks": sorted({n for r, n, _ in found if r == "asks"})})


def _openapi(out: ParsedFile, root) -> None:  # noqa: ANN001
    """Addresses that an OpenAPI document describes, with the names it gives to their handlers."""
    pairs = {"block_mapping_pair", "flow_pair", "pair"}
    key_of = lambda n: _say(n.child_by_field_name("key")).strip("\"' ")  # noqa: E731

    def below(n) -> list:  # noqa: ANN001
        found, stack = [], list(n.named_children)
        while stack:
            c = stack.pop(0)
            if c.type in pairs:
                found.append(c)
            elif c.type in ("block_node", "block_mapping", "flow_node", "flow_mapping", "object", "document", "stream"):
                stack = list(c.named_children) + stack
        return found

    value = lambda p: p.child_by_field_name("value")  # noqa: E731
    paths = next((value(p) for p in below(root) if key_of(p) == "paths" and value(p) is not None), None)
    base = next((_say(value(p)).strip("\"' ") for p in below(root) if key_of(p) == "basePath" and value(p) is not None), "")
    for p in below(_Box([paths])) if paths is not None else ():
        path = key_of(p)
        if not path.startswith("/") or value(p) is None:
            continue
        inside = below(_Box([value(p)]))
        shared = next((_say(value(x)).strip("\"' ") for x in inside if key_of(x) == "x-swagger-router-controller" and value(x) is not None), "")
        for op in inside:
            if key_of(op) not in _HTTP or value(op) is None:
                continue
            given = {key_of(x): _say(value(x)).strip("\"' ") for x in below(_Box([value(op)])) if value(x) is not None and value(x).end_byte - value(x).start_byte < 300}
            out.wires.append({"kind": "described", "line": op.start_point[0] + 1, "method": key_of(op).upper(), "path": base.rstrip("/") + path, "handler": given.get("operationId", ""), "in": given.get("x-swagger-router-controller", shared) or (given.get("operationId", "").rpartition(".")[0])})


class _Box:
    """Some nodes under one roof."""

    def __init__(self, nodes: list):
        self.named_children = nodes


def _held(out: ParsedFile, decoded: str) -> None:
    """Documents in a file: each is asked for where the variable that holds it is used, or where it stands."""
    for op, name, line, start in documents(decoded):
        before = decoded[max(0, start - 300): start + 1]
        held = re.search(r"(?:const|let|var|val|final|static)?\s*\b(\w+)\s*(?::[^=\n]*)?=\s*(?:/\*[^*]*\*/\s*)?(?:\w+\(?\s*)?[`\"']{1,3}\s*(?:#[^\n]*\n\s*)*$", before)
        out.wires.append({"kind": "document", "op": op, "name": name, "line": line, "held": held[1] if held else ""})


def _say(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def _resolver_maps(out: ParsedFile, root) -> None:  # noqa: ANN001
    """``{ Query: { feed, user: (_, args) => ... } }``, and ``{ Query }`` where another file holds the functions."""
    stack, left = [root], 40_000
    while stack and (left := left - 1) > 0:
        n = stack.pop()
        if n.type == "object":
            for c in n.named_children:
                if c.type == "shorthand_property_identifier" and _say(c) in _ROOTS:
                    out.wires.append({"kind": "resolvers", "op": _ROOTS[_say(c)], "name": _say(c), "line": c.start_point[0] + 1})
                elif c.type == "pair" and (op := _ROOTS.get(_say(c.child_by_field_name("key")).strip("\"'"))):
                    value = c.child_by_field_name("value")
                    if value.type == "identifier":
                        out.wires.append({"kind": "resolvers", "op": op, "name": _say(value), "line": c.start_point[0] + 1})
                    for f in value.named_children if value.type == "object" else ():
                        name = _say(f.child_by_field_name("key") or f.child_by_field_name("name")) if f.type in ("pair", "method_definition") else _say(f) if f.type == "shorthand_property_identifier" else ""
                        v = f.child_by_field_name("value") if f.type == "pair" else None
                        if name:
                            out.wires.append({"kind": "resolver", "op": op, "name": name, "line": f.start_point[0] + 1, "handler": _say(v) if v is not None and v.type in ("identifier", "member_expression") else name})
        stack.extend(n.named_children)


def _trpc(out: ParsedFile, root) -> None:  # noqa: ANN001
    stack, left = [root], 40_000
    while stack and (left := left - 1) > 0:
        n = stack.pop()
        stack.extend(n.named_children)
        if n.type != "call_expression" or not re.search(r"(?:^|\.)(?:router|createTRPCRouter|createRouter|createCallerFactory|mergeRouters)$", _say(n.child_by_field_name("function"))[-60:]):
            continue
        args = n.child_by_field_name("arguments")
        up = n.parent
        while up is not None and up.type in ("await_expression", "as_expression", "satisfies_expression", "parenthesized_expression"):
            up = up.parent
        name = _say(up.child_by_field_name("name")) if up is not None and up.type == "variable_declarator" else "*default" if up is not None and up.type == "export_statement" else ""
        if up is not None and up.type == "pair":
            continue  # written inside another router, which reads it
        rows: list[dict] = []

        def read(box, prefix: str, depth: int = 0, rows: list[dict] = rows) -> None:  # noqa: ANN001
            for c in box.named_children:
                if c.type == "shorthand_property_identifier":
                    rows.append({"at": f"{prefix}{_say(c)}", "router": _say(c), "line": c.start_point[0] + 1})
                    continue
                key, value = c.child_by_field_name("key"), c.child_by_field_name("value")
                if c.type != "pair" or value is None or depth > 6:
                    continue
                at = prefix + _say(key).strip("\"'")
                if value.type in ("identifier", "member_expression"):
                    rows.append({"at": at, "router": _say(value), "line": c.start_point[0] + 1})
                elif value.type == "call_expression":
                    f = _say(value.child_by_field_name("function"))
                    last = f.rsplit(".", 1)[-1]
                    inner = next((x for x in value.child_by_field_name("arguments").named_children if x.type == "object"), None) if value.child_by_field_name("arguments") is not None else None
                    if last in ("query", "mutation", "subscription"):
                        fn = next(iter(value.child_by_field_name("arguments").named_children), None)
                        rows.append({"at": at, "op": last.upper(), "line": c.start_point[0] + 1, "end": c.end_point[0] + 1, "handler": _say(fn) if fn is not None and fn.type in ("identifier", "member_expression") else ""})
                    elif re.search(r"(?:^|\.)(?:router|createTRPCRouter|createRouter)$", f) and inner is not None:
                        read(inner, at + ".", depth + 1)

        for a in args.named_children if args is not None else ():
            if a.type == "object":
                read(a, "")
            elif a.type in ("identifier", "member_expression"):
                rows.append({"at": "", "router": _say(a), "line": a.start_point[0] + 1})
        for r in rows:
            if "op" in r and not r["handler"] and not any(s.kind in FUNCTION_KINDS and r["line"] <= s.start_line <= r["end"] for s in out.symbols):
                _give_name(out, r["at"].rsplit(".", 1)[-1], r["line"], r["end"])  # greeting: procedure.query(() => ...)
        if rows:
            out.wires.append({"kind": "trpc", "line": n.start_point[0] + 1, "on": name, "rows": rows[:600]})


def _give_name(out: ParsedFile, name: str, first: int, last: int) -> None:
    """A function that is written inside a list gets a symbol of its own, and what it does belongs to it."""
    me = len(out.symbols)
    inside = [i for i, s in enumerate(out.symbols) if s.start_line <= first and last <= s.end_line and s.kind in FUNCTION_KINDS]
    owner = max(inside, key=lambda i: out.symbols[i].start_line, default=None)
    out.symbols.append(Symbol(name, "function", first, last, signature=f"{name}: procedure", parent=owner, exported=True, name_line=first, meta={"route": True}))
    for box in (out.calls, out.http_calls):
        for x in box:
            if first <= x.line <= last and x.caller == owner:
                x.caller = me


def _marks(out: ParsedFile) -> None:
    """Operations that decorators, annotations or the names of classes give away."""
    lang = out.language
    note = lambda op, name, i: out.wires.append({"kind": "resolver", "op": op, "name": name, "line": out.symbols[i].name_line, "symbol": i})  # noqa: E731
    for i, s in enumerate(out.symbols):
        if s.kind not in FUNCTION_KINDS:
            if lang == "python" and s.kind == "class" and s.name in _ROOTS and s.meta.get("attrs"):
                for a in s.meta["attrs"]:  # create_user = CreateUser.Field()
                    if m := re.match(r"(\w+)\.Field\(", str(a.get("value") or a.get("type") or "")):
                        out.wires.append({"kind": "resolver", "op": _ROOTS[s.name], "name": _camel(a["name"]), "line": a["line"], "handler": f"{m[1]}.mutate"})
            continue
        owner = out.symbols[s.parent] if s.parent is not None else None
        marks = s.meta.get("decorators", ())
        if lang == "typescript" and owner is not None and any(d.startswith("@Resolver") for d in owner.meta.get("decorators", ())):
            for d in marks:
                if m := _DECORATED.match(d):
                    named = re.search(r"\bname\s*:\s*[\"'`](\w+)", m[2] or "") or re.match(r"\s*[\"'`](\w+)[\"'`]", m[2] or "")
                    note(m[1].upper(), named[1] if named else s.name, i)
        elif lang in ("java", "kotlin"):
            for d in marks:
                if m := _DGS.search(d):
                    note(m[1].upper(), (m[2] or (m[3][:1].lower() + m[3][1:] if m[3] else "")) or s.name, i)
                elif (m := _DECORATED.match(d)) and "Mapping" in d.split("(")[0]:
                    named = re.search(r"\"(\w+)\"", m[2] or "")
                    note(m[1].upper(), named[1] if named else s.name, i)
        elif lang == "python":
            if owner is not None and owner.name in _ROOTS and s.name.startswith("resolve_"):
                note(_ROOTS[owner.name], _camel(s.name[8:]), i)
            elif owner is not None and owner.name in _ROOTS and any(re.match(r"@(?:strawberry\.)?(?:\w+\.)?(?:field|mutation|subscription)\b", d) for d in marks):
                note(_ROOTS[owner.name], _camel(s.name), i)
            else:
                for d in marks:
                    if m := re.match(r"@(query|mutation|subscription)\.(?:field|source)\(\s*[\"'](\w+)", d):
                        note(m[1].upper(), m[2], i)
        elif lang == "go" and (m := re.fullmatch(r"(query|mutation|subscription)Resolver", str(s.meta.get("owner", "")))):
            note(m[1].upper(), s.name[:1].lower() + s.name[1:], i)


def _camel(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(r[:1].upper() + r[1:] for r in rest)


# ---- all files --------------------------------------------------------------------------------------
Row = tuple[str, str, str, int, str, str, "SymRef | None"]  # method, path, file, line, framework, handler, symbol


def endpoints(k: Linker) -> list[Row]:
    return [*_graphql(k), *_trpc_routes(k), *_grpc(k)]


def described(k: Linker) -> list[Row]:
    """Addresses that only an OpenAPI document states. Where the code states them as well, the code comes first."""
    from .frameworks import norm_path
    from .linking import is_test_path
    shape = lambda path: re.sub(r"\{[^}]*\}", "{}", norm_path(path)).rstrip("/")  # noqa: E731
    known = {(e.method, shape(e.path)) for e in k.out.endpoints}
    ends: dict[str, set[str]] = defaultdict(set)
    for method, path in known:
        ends[method].add(path)
    out: list[Row] = []
    for path, pf in sorted(k.files.items(), key=lambda x: (x[0].count("/"), x[0])):
        if pf.language not in ("yaml", "json") or is_test_path(path) or re.search(r"(^|/)(node_modules|vendor|testdata)/", path):
            continue
        for w in pf.wires:
            if w["kind"] != "described":
                continue
            at = shape(w["path"])
            if (w["method"], at) in known or ("ANY", at) in known or len(at) > 1 and any(x.endswith(at) for x in ends[w["method"]] | ends["ANY"]):
                continue  # a prefix can come from the server that the document names
            known.add((w["method"], at))
            name = w["handler"].rpartition(".")[2]
            ref = None
            if re.fullmatch(r"\w+", name):
                fits = [r for fam in ("jvm", "js", "python", "go", "csharp", "php", "ruby", "rust") for r in k.names.get((fam, name), ()) if k.sym(r).kind in FUNCTION_KINDS and not is_test_path(r[0]) and not re.search(r"(?i)client|/gen/|generated|mock", r[0])]
                near = re.sub(r"^.*[./]", "", w["in"])
                fits = [r for r in fits if near and (k.enclosing_type(*r) and k.sym(k.enclosing_type(*r)).name.lower() == near.lower() or posixpath.splitext(posixpath.basename(r[0]))[0].lower() == near.lower())] or fits
                if len({(r[0], str(k.enclosing_type(*r))) for r in fits}) == 1:  # the first of several overloads
                    ref = fits[0]
            out.append((w["method"], norm_path(w["path"]), path, w["line"], "OpenAPI", k.sym(ref).name if ref else w["handler"], ref))
    return out


def _named(k: Linker, path: str, name: str, line: int) -> SymRef | None:
    from .model import CallRef
    head, _, last = name.rpartition(".")
    hit = k.resolve_call(path, CallRef(last, line, head, k._around(path, line), via="." if head else "")) or (k.lookup(path, name) if not head else None)
    if hit:
        return hit[0]
    if head and (owner := k._type_named(path, head.rsplit(".", 1)[-1])) and (m := k.member(owner[0], last)):
        return m[0]
    return next(((path, i) for i, s in enumerate(k.files[path].symbols) if s.name == last and s.kind in FUNCTION_KINDS and s.start_line == line), None)


def _graphql(k: Linker) -> list[Row]:
    schema: dict[tuple[str, str], tuple[str, dict]] = {}
    solved: dict[tuple[str, str], tuple[str, dict, SymRef | None]] = {}
    sets: list[tuple[str, dict]] = []
    from .linking import is_test_path
    for path, pf in sorted(k.code.items(), key=lambda x: (is_test_path(x[0]), x[0].count("/"), x[0])):
        for w in pf.wires:
            if w["kind"] == "operation":
                schema.setdefault((w["op"], _plain(w["name"])), (path, w))
            elif w["kind"] == "resolver":
                ref = (path, w["symbol"]) if "symbol" in w else _named(k, path, w["handler"], w["line"])
                if (key := (w["op"], _plain(w["name"]))) not in solved or solved[key][2] is None:
                    solved[key] = path, w, ref
            elif w["kind"] == "resolvers":
                sets.append((path, w))
    for path, w in sets:
        home, orig = k.bindings.get(path, {}).get(w["name"], ("", ""))
        if not home:
            continue
        for (op, plain), (_, op_w) in schema.items():
            if op == w["op"] and (op, plain) not in solved and (at := next((k.top[home][n] for n in (op_w["name"], f"{op_w['name']}Resolver") if n in k.top[home]), None)) is not None:
                solved[(op, plain)] = home, op_w, (home, at)
        del orig
    out: list[Row] = []
    for key, (path, w) in schema.items():
        ref = solved[key][2] if key in solved else None
        out.append((w["op"], w["name"], path, w["line"], "GraphQL", k.sym(ref).name if ref else "", ref))
    out += [(w["op"], w["name"], path, w["line"], "GraphQL", k.sym(ref).name if ref else w.get("handler", ""), ref) for key, (path, w, ref) in solved.items() if key not in schema]
    return out


def _trpc_routes(k: Linker) -> list[Row]:
    routers = {(p, w["on"]): w for p, pf in k.code.items() for w in pf.wires if w["kind"] == "trpc"}
    if not routers:
        return []

    def find(path: str, name: str) -> tuple[str, str] | None:
        if (path, name) in routers:
            return path, name
        home, orig = k.bindings.get(path, {}).get(name, ("", ""))
        if home and (at := next(((home, n) for n in (orig, k.files[home].default_export, "*default", name) if (home, n) in routers), None)):
            return at
        ref = k._exported(home, orig) if home else None
        return (ref[0], k.sym(ref).name) if ref and (ref[0], k.sym(ref).name) in routers else None

    inner = {at for (p, _), w in routers.items() for r in w["rows"] if "router" in r and (at := find(p, r["router"]))}
    out: list[Row] = []

    def walk(at: tuple[str, str], prefix: str, seen: tuple) -> None:
        for r in routers[at]["rows"]:
            name = ".".join(x for x in (prefix, r["at"]) if x)
            if "op" in r:
                ref = _named(k, at[0], r["handler"], r["line"]) if r["handler"] else next(((at[0], i) for i, s in enumerate(k.files[at[0]].symbols) if s.kind in FUNCTION_KINDS and r["line"] <= s.start_line <= r["end"]), None)
                out.append((r["op"], name, at[0], r["line"], "tRPC", k.sym(ref).name if ref else "", ref))
            elif (to := find(at[0], r["router"])) and to not in seen and len(out) < 3000:
                walk(to, name, (*seen, to))

    for at in routers:
        if at not in inner:
            walk(at, "", (at,))
    return out


def _services(k: Linker) -> dict[str, list[tuple[str, str, list[tuple[str, int]]]]]:
    """service -> (file, its whole name, its methods with their lines), from the .proto files."""
    out: dict[str, list] = defaultdict(list)
    seen = set()
    for path, pf in sorted(k.code.items(), key=lambda x: (x[0].count("/"), x[0])):
        if pf.language != "proto" or re.search(r"(^|/)(google|third_party|grpc/health)/", path):
            continue
        package = next((w.get("package", "") for w in pf.wires if w["kind"] == "mentions"), "")
        for i, s in enumerate(pf.symbols):
            whole = f"{package}.{s.name}".strip(".")
            if s.kind == "service" and whole not in seen:  # each part of a program often has its own copy of the file
                seen.add(whole)
                out[s.name].append((path, whole, [(x.name, x.name_line) for x in pf.symbols if x.kind == "rpc" and x.parent == i]))
    return out


def _spellings(service: str) -> set[str]:
    return {service, service.removesuffix("Service"), f"{service}Service"}


def _grpc(k: Linker) -> list[Row]:
    services = _services(k)
    if not services:
        return []
    serving = [(p, w) for p, pf in k.code.items() for w in pf.wires if w["kind"] == "grpc" and w["serves"]]
    out: list[Row] = []
    for name, places in services.items():
        homes = [p for p, w in serving if any(name in _spellings(x) or x == name for x in w["serves"])]
        near = {q for p in homes for q in ([p] if k.files[p].language != "go" else k.by_dir.get(posixpath.dirname(p), ()))}
        for proto, whole, methods in places:
            for method, line in methods:
                wanted = {_plain(method)}
                found = [(p, i) for p in sorted(near) if not MADE_BY_PROTOC.search(p) for i, s in enumerate(k.files[p].symbols) if s.kind in FUNCTION_KINDS and _plain(s.name) in wanted and not re.search(r"(?i)client|stub|mock|fake", str(s.meta.get("owner", "")))]
                offered = [r for r in found if k.sym(r).parent is not None or "owner" in k.sym(r).meta or k.files[r[0]].language in _JS]
                found = offered or found
                ref = found[0] if found and len({p for p, _ in found}) == 1 else None
                out.append(("RPC", f"/{whole}/{method}", proto, line, "gRPC", k.sym(ref).name if ref else "", ref))
    return out


def requests(k: Linker, rows: list[Row]) -> dict[str, list[HttpCall]]:
    """Calls of operations, for each file."""
    out: dict[str, list[HttpCall]] = defaultdict(list)
    if any(r[4] == "GraphQL" for r in rows):
        _asked(k, out)
    offered = {(r[0], r[1]) for r in rows if r[4] == "tRPC"}
    if offered:
        for path, pf in k.code.items():
            if pf.language not in _JS:
                continue
            for c in pf.calls:
                op = _TRPC_CALLS.get(c.name)
                if op and "." in c.receiver:
                    steps = [re.sub(r"\(.*", "", x) for x in c.receiver.split(".")]
                    if to := next((x for at in (1, 2, 3) if (op, x := ".".join(steps[at:])) in offered), None):
                        out[path].append(HttpCall(op, to, c.line, c.caller))
    services = _services(k) if any(r[4] == "gRPC" for r in rows) else {}
    asking: dict[str, set[str]] = defaultdict(set)
    for path, pf in k.code.items() if services else ():
        for w in pf.wires:
            if w["kind"] == "grpc" and w["asks"] and not MADE_BY_PROTOC.search(path):
                for p in [path] if pf.language != "go" else k.by_dir.get(posixpath.dirname(path), ()):  # a client is often a field of a struct beside
                    asking[p].update(w["asks"])
    for path, names in asking.items():
        if MADE_BY_PROTOC.search(path):
            continue
        methods = defaultdict(set)
        for s, places in services.items():
            if any(s in _spellings(x) for x in names):
                for _, whole, found in places:
                    for m, _ in found:
                        methods[_plain(m)].add(f"/{whole}/{m}")
        for c in k.files[path].calls:
            to = methods.get(_plain(c.name), ()) if c.receiver and c.kind == "call" else ()
            if len(to) > 1 and (said := [x for x in to if x.split("/")[1].rsplit(".", 1)[-1].lower().removesuffix("service") in c.receiver.lower()]):
                to = said
            if len(to) == 1:
                hit = k.resolve_call(path, c)
                if hit is None or MADE_BY_PROTOC.search(hit[0][0]) or k.files[hit[0][0]].language == "proto" or hit[1] < 0.8:
                    out[path].append(HttpCall("RPC", next(iter(to)), c.line, c.caller))
    return out


def _asked(k: Linker, out: dict[str, list[HttpCall]]) -> None:
    held: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for path, pf in k.code.items():
        for w in pf.wires:
            if w["kind"] == "document":
                if w["held"]:
                    held[(path, w["held"])].append(w)
                else:
                    out[path].append(HttpCall(w["op"], w["name"], w["line"], k._around(path, w["line"])))
    used = set()
    names = {n for _, n in held}
    for path, pf in k.code.items() if held else ():
        for c in pf.calls:
            for a in c.args[:2]:
                if a in names or a in k.bindings.get(path, {}):
                    home, orig = k.bindings.get(path, {}).get(a, (path, a))
                    for w in held.get((home, orig), ()):
                        used.add((home, orig))
                        out[path].append(HttpCall(w["op"], w["name"], c.line, c.caller))
    for (path, name), found in held.items():
        if (path, name) not in used:
            out[path] += [HttpCall(w["op"], w["name"], w["line"], k._around(path, w["line"])) for w in found]

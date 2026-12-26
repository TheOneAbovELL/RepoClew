"""Which fields an answer has, which fields a handler reads from a request, and which fields a request is sent with.

Only what the syntax settles is claimed. An object that is put together elsewhere, spread into another one or handed to
other code is ``open``: it has the fields that are listed and may have more, so nothing may be concluded from a name that
is missing. That is the more useful mistake, because a wrong alarm costs more than a miss.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from tree_sitter import Node

from .explain import CATCH, first_line, fld
from .flow import AWAIT, CALLS, FUNCTIONS, JS, MEMBER, RETURNS, Function, find_function, squash
from .flow_facts import _arguments, _keyword, callee_of
from .parsing import parse_tree, text

LANGUAGES = JS | {"python", "php", "go"}
MAX_KEYS, MAX_VISITED, MAX_ANSWERS = 80, 60_000, 30
_NAMES = {"identifier", "variable_name", "shorthand_property_identifier"}
_THROUGH = {"parenthesized_expression", "as_expression", "satisfies_expression", "non_null_expression", "type_assertion", "literal_element", *AWAIT}
_LITERAL = {"dictionary", "object", "array_creation_expression", "composite_literal"}
_LOOKED_AT = re.compile(r"^(jsonify|json|jsonp|send|JSON|IndentedJSON|dumps|stringify|print|len|JsonResponse|JSONResponse|Response|make_response|log|info|debug|warn|error|warning|isinstance|String|Boolean)$")
_SAME = {"get", "items", "keys", "values", "copy"}
_ERROR = re.compile(r"(?i)bad|unauth|forbidden|not_?found|conflict|error|unprocess|gone|too_?many|unavailable|teapot|invalid|not_?allowed|failed")
_FINE = re.compile(r"(?i)(^|[._])(status_?)?(\d{3}_)?(ok|created|accepted|no_?content)$")


def _find(language: str, source: bytes, line: int, root: Node | None) -> Function | None:
    if language not in LANGUAGES:
        return None
    if root is None:
        tree = parse_tree(language, source)
        root = tree.root_node if tree is not None else None
    return find_function(root, language, line) if root is not None else None


def _walk(n: Node, nested: bool = True) -> Iterator[Node]:
    stack, count = [n], 0
    while stack and count < MAX_VISITED:
        c = stack.pop()
        count += 1
        if c is not n and not nested and c.type in FUNCTIONS:
            continue
        yield c
        stack.extend(reversed(c.children))


def _key(n: Node | None) -> str:
    """A key that is written as text. Empty when it is worked out."""
    if n is None:
        return ""
    raw = text(n).strip()
    if n.type in ("property_identifier", "string", "string_literal", "interpreted_string_literal", "raw_string_literal", "encapsed_string", "literal_element") or n.type == "shorthand_property_identifier":
        m = re.fullmatch(r"(?:[bBrRuU]{1,2}(?=[\"']))?([\"'`]?)([^\"'`{}$\\]{1,100})\1", raw)
        return m[2] if m and (m[1] or n.type.endswith("identifier")) else ""
    return ""


def _shape(n: Node | None, **more) -> dict:  # noqa: ANN003
    return {"line": first_line(n) if n is not None else 0, "keys": [], "open": False, "many": False, "type": "", "call": None, "status": "", "outcome": "success", "text": squash(text(n), 160) if n is not None else ""} | more


def _add(s: dict, name: str, n: Node) -> None:
    if len(s["keys"]) >= MAX_KEYS:
        s["open"] = True
    elif all(k["name"] != name for k in s["keys"]):
        s["keys"].append({"name": name, "line": first_line(n)})


def _join(a: dict, b: dict) -> dict:
    """One of two objects: the fields of both, and as open as the more open one."""
    out = a | {"keys": list(a["keys"]), "open": a["open"] or b["open"] or a["many"] != b["many"] or bool(a["type"] or b["type"] or a["call"] or b["call"]), "type": "", "call": None}
    for k in b["keys"]:
        if all(k["name"] != x["name"] for x in out["keys"]):
            out["keys"].append(k)
    return out


class Values:
    """What objects inside one function are made of."""

    def __init__(self, language: str, fn: Function):
        self.lang, self.fn = language, fn
        self.body = fn.body or fn.node
        self._known: dict[str, dict] = {}
        self._places: dict[str, list[Node]] | None = None

    def of(self, n: Node | None, depth: int = 0) -> dict:
        if n is None or depth > 6:
            return _shape(n, open=True)
        while n.type in _THROUGH and n.named_child_count:
            typed = fld(n, "type") if n.type in ("as_expression", "satisfies_expression") else None
            if typed is None and n.type == "as_expression" and n.named_child_count > 1:
                typed = n.named_children[-1]
            if typed is not None and re.fullmatch(r"[A-Z]\w+(\[\])?", text(typed)):
                return _shape(n, type=text(typed).rstrip("[]"), many=text(typed).endswith("[]"))
            n = n.named_children[0]
        t = n.type
        if t in _LITERAL:
            return self.literal(n, depth)
        if t in ("list", "array", "tuple"):
            items = [c for c in n.named_children if c.type != "comment"]
            if not items or t == "tuple":
                return _shape(n, open=True, many=True)
            return self.several([self.of(c, depth + 1) for c in items], n)
        if t in ("list_comprehension", "generator_expression"):
            return self.several([self.of(fld(n, "body") or n.named_children[0], depth + 1)], n)
        if t in ("conditional_expression", "ternary_expression") and n.named_child_count >= 3:
            yes, no = (n.named_children[0], n.named_children[2]) if self.lang == "python" else (fld(n, "consequence", "body") or n.named_children[1], fld(n, "alternative") or n.named_children[2])
            return _join(self.of(yes, depth + 1), self.of(no, depth + 1)) | {"line": first_line(n)}
        if t in _NAMES:
            return self.local(text(n), depth) | {"line": first_line(n)}
        if t in CALLS:
            return self.made(n, depth)
        return _shape(n, open=True)

    def several(self, parts: list[dict], n: Node) -> dict:
        out = parts[0] | {"keys": list(parts[0]["keys"])}
        for p in parts[1:]:
            out = _join(out, p)
        return out | {"line": first_line(n), "open": out["open"] or any(p["many"] for p in parts), "many": True}

    def literal(self, n: Node, depth: int) -> dict:
        out = _shape(n)
        box = n
        if n.type == "composite_literal":
            kind = text(fld(n, "type"))
            if not re.fullmatch(r"(\w+\.)?(H|M|Map)|map\[string\](any|interface\{\}|string|int\w*|bool)", kind):
                name = re.sub(r"^[\[\]*&]+", "", kind)
                return _shape(n, type=name, many=kind.startswith("[]")) if re.fullmatch(r"[A-Z]\w*", name) else _shape(n, open=True)
            box = fld(n, "body") or n
        plain = 0
        for c in box.named_children:
            if c.type in ("comment",):
                continue
            if c.type == "shorthand_property_identifier":
                _add(out, text(c), c)
                continue
            if c.type in ("pair", "keyed_element", "array_element_initializer") and c.named_child_count > 1:
                if name := _key(fld(c, "key") or c.named_children[0]):
                    _add(out, name, c)
                else:
                    out["open"] = True
                continue
            if c.type == "method_definition" and (name := text(fld(c, "name"))):
                _add(out, name, c)
                continue
            if c.type == "array_element_initializer" and c.named_child_count == 1 and not text(c).startswith("..."):
                plain += 1
                continue
            out["open"] = True  # spread, or something that is not a key
        if plain:  # a PHP list
            return _shape(n, open=True, many=True)
        return out

    def made(self, n: Node, depth: int) -> dict:
        _, recv, name, whole = callee_of(n)
        args = _arguments(n)
        if whole == "dict" and self.lang == "python" and args and all(_keyword(a) for a in args):
            out = _shape(n)
            for a in args:
                _add(out, _keyword(a), a)
            return out
        if name == "map" and self.lang in JS and recv is not None and args and args[0].type in ("arrow_function", "function_expression"):
            body = fld(args[0], "body")
            if body is not None and body.type == "statement_block":
                ends = [c for c in _walk(body, nested=False) if c.type in RETURNS]
                body = ends[0].named_children[0] if len(ends) == 1 and ends[0].named_child_count else None
            return self.several([self.of(body, depth + 1)], n)
        if n.type in ("new_expression", "object_creation_expression") or self.lang == "python" and re.fullmatch(r"[A-Z]\w*[a-z]\w*", whole):
            return _shape(n, type=name) if re.fullmatch(r"[A-Z]\w*", name) else _shape(n, open=True)
        return _shape(n, open=True, call={"name": name, "line": first_line(n)})

    def places(self, name: str) -> list[Node]:
        if self._places is None:
            self._places = {}
            for c in _walk(self.fn.node):
                if c.type in _NAMES:
                    self._places.setdefault(text(c), []).append(c)
        return self._places.get(name, [])

    def local(self, name: str, depth: int) -> dict:
        """What a variable of this function holds, when every use of it can be read."""
        if name in self._known:
            return self._known[name]
        self._known[name] = _shape(None, open=True)  # for a variable that is made of itself
        base: dict | None = None
        more: list[tuple[str, Node]] = []
        unclear = False
        for c in self.places(name):
            p = c.parent
            if p is None:
                continue
            t = p.type
            if t == "expression_list" and p.named_child_count == 1:
                c, p = p, p.parent
                t = p.type
            if t in ("assignment", "assignment_expression", "variable_declarator", "short_var_declaration", "assignment_statement", "var_spec") and (fld(p, "left", "name") == c or p.named_children[0] == c):
                value = fld(p, "right", "value")
                if value is not None and value.type == "expression_list" and value.named_child_count == 1:
                    value = value.named_children[0]
                typed = re.fullmatch(r":?\s*([A-Z]\w+)(\[\])?", text(fld(p, "type")).strip())
                if value is None:
                    unclear = True
                    continue
                found = _shape(value, type=typed[1], many=bool(typed[2])) if typed else self.of(value, depth + 1)
                base = found if base is None else _join(base, found)
            elif t in MEMBER | {"subscript", "subscript_expression", "index_expression"} and p.named_children[0] == c:
                up = p.parent
                key = p.named_children[-1]
                if up is not None and up.type in ("assignment", "assignment_expression", "assignment_statement") and fld(up, "left") == p or up is not None and up.type == "expression_list" and up.parent is not None and fld(up.parent, "left") == up:
                    if said := _key(key) or (text(key) if t in MEMBER else ""):
                        more.append((said, p))
                    else:
                        unclear = True
                elif up is not None and up.type in CALLS and fld(up, "function") == p and text(key) not in _SAME:
                    unclear = True
            elif t in ("arguments", "argument_list", "argument", "keyword_argument"):
                call = p
                while call is not None and call.type not in CALLS:
                    call = call.parent
                if call is None or not _LOOKED_AT.match(callee_of(call)[2]):
                    unclear = True
            elif t in ("spread_element", "dictionary_splat", "unary_expression", "reference_expression", "augmented_assignment", "augmented_assignment_expression"):
                unclear = unclear or t not in ("spread_element", "dictionary_splat")
            elif "parameter" in t or t in ("arrow_function", "global_statement", "nonlocal_statement"):
                unclear = True
        out = base if base is not None else _shape(None, open=True)
        out = out | {"keys": list(out["keys"]), "open": out["open"] or unclear}
        if more and (out["type"] or out["call"]):
            out |= {"open": True}
        for said, at in more:
            _add(out, said, at)
        self._known[name] = out
        return out


# ---- what a handler answers -----------------------------------------------------------------
_PY_ANSWER = re.compile(r"^(?:\w+\.)*(jsonify|JsonResponse|JSONResponse|ORJSONResponse|UJSONResponse|Response|make_response)$")
_PY_PAGE = re.compile(r"^(?:\w+\.)*(render\w*|redirect|send_file|send_from_directory|HttpResponse\w*|HTMLResponse|PlainTextResponse|RedirectResponse|FileResponse|StreamingResponse|TemplateResponse|abort)$")
_JS_ANSWER = re.compile(r"^(?:(?:NextResponse|Response)\.json|(?:c|ctx|context)\.json|(?:\w+\.)?(?:res|response|reply|rep)\b.*\.(?:json|jsonp|send))$", re.S)


def _outcome(status: str, n: Node | None) -> str:
    if re.fullmatch(r"\d{3}", status):
        return "error" if status >= "400" else "success"
    if status:
        return "success" if _FINE.search(status) else "error" if _ERROR.search(status) else "either"
    while n is not None and n.type not in FUNCTIONS:
        if n.type in CATCH:
            return "either"
        n = n.parent
    return "success"


def answers(language: str, source: bytes, line: int, returned: bool, root: Node | None = None) -> dict:
    """{"supported", "answers": shapes, "open": whether other code can answer too}. ``returned``: what is returned is the answer."""
    fn = _find(language, source, line, root)
    if fn is None:
        return {"supported": False, "answers": [], "open": True}
    v = Values(language, fn)
    out: list[dict] = []
    escapes = False

    def give(value: Node | None, at: Node, status: str = "") -> None:
        if len(out) < MAX_ANSWERS:
            out.append(v.of(value) | {"line": first_line(at), "status": status, "outcome": _outcome(status, at), "text": squash(text(at), 160)})

    def python(value: Node | None, at: Node) -> None:
        status = ""
        while value is not None and value.type in _THROUGH and value.named_child_count:
            value = value.named_children[0]
        if value is not None and value.type in ("tuple", "expression_list") and value.named_child_count > 1:
            status, value = text(value.named_children[1]), value.named_children[0]
        if value is None or value.type in ("none", "string", "concatenated_string"):
            return
        if value.type in CALLS:
            whole = callee_of(value)[3]
            args = _arguments(value)
            if _PY_PAGE.match(whole):
                return
            if _PY_ANSWER.match(whole):
                named = {_keyword(a): fld(a, "value") for a in args if _keyword(a)}
                status = text(named.pop("status_code", None)) or text(named.pop("status", None)) or status
                plain = [a for a in args if not _keyword(a)]
                if whole.endswith("jsonify") and not plain and named and "" not in named:
                    shape = _shape(value, status=status, outcome=_outcome(status, at))
                    for a in args:
                        _add(shape, _keyword(a), a)
                    out.append(shape | {"line": first_line(at), "text": squash(text(at), 160)})
                    return
                if len(plain) > 1 and not status and re.search(r"make_response|Response$", whole):
                    status = text(plain[1])
                inner = plain[0] if plain else named.get("content") or named.get("data")
                if inner is not None and inner.type in CALLS and _PY_ANSWER.match(callee_of(inner)[3]):
                    before = len(out)
                    python(inner, at)
                    for x in out[before:]:
                        x |= {"status": status, "outcome": _outcome(status, at)} if status else {}
                    return
                give(inner, at, status)
                return
        give(value, at, status)

    handles = None  # the name under which the answer object arrives
    if language in JS:
        names = [text(c) for c in _walk(fld(fn.node, "parameters", "parameter") or fn.node, nested=False) if c.type == "identifier"][:6]
        handles = next((x for x in names if re.fullmatch(r"res|response|reply|rep", x)), None)
    for c in _walk(v.body, nested=language in JS):
        if language == "python":
            if returned and c.type == "return_statement" and not _inner(c, fn):
                python(c.named_children[0] if c.named_child_count else None, c)
        elif c.type in CALLS:
            _, recv, name, whole = callee_of(c)
            args = _arguments(c)
            if language in JS and _JS_ANSWER.match(whole):
                said = re.search(r"\.(?:status|code)\(([^()]*)\)", whole) or re.search(r"\.(?:status|code)\(([^()]*)\)", text(recv))
                status = said[1] if said else ""
                if not said and len(args) > 1 and not re.match(r"(?:\w+\.)?(?:res|reply|rep)\b", whole):
                    status = text(args[1]) if re.fullmatch(r"\d{3}", text(args[1])) else (re.search(r"status:\s*([\w.]+)", text(args[1])) or ["", ""])[1]
                if args and not (name == "send" and args[0].type in ("string", "template_string", "number")):
                    give(args[0], c, status)
            elif language in JS and handles and any(text(a) == handles for a in args):
                escapes = True  # another function can answer in its place
            elif language == "go" and name in ("JSON", "IndentedJSON", "PureJSON", "AbortWithStatusJSON", "SecureJSON") and len(args) > 1:
                give(args[1], c, text(args[0]))
            elif language == "php" and name == "json" and re.search(r"response\(\)$|Response$", text(recv)) and args:
                give(_only(args[0]), c, text(_only(args[1])) if len(args) > 1 else "")
        elif returned and c.type in RETURNS and c.named_child_count and not _inner(c, fn):
            value = c.named_children[0]
            whole = callee_of(value)[3] if value.type in CALLS else ""
            if language == "php" and value.type == "array_creation_expression" or language in JS and not _JS_ANSWER.match(whole):
                give(value, c)
        elif language in JS and c.type == "assignment_expression" and text(fld(c, "left")) in ("ctx.body", "ctx.response.body"):
            give(fld(c, "right"), c)
    if returned and language in JS and fn.body is not None and fn.body.type not in ("statement_block",):
        give(fn.body, fn.body)
    return {"supported": True, "answers": out, "open": escapes}


def _inner(n: Node, fn: Function) -> bool:
    """Whether a statement belongs to a function inside this one."""
    p = n.parent
    while p is not None and p != fn.node:
        if p.type in FUNCTIONS:
            return True
        p = p.parent
    return False


def _only(n: Node) -> Node:
    return n.named_children[0] if n.type == "argument" and n.named_child_count == 1 else n


# ---- what a handler reads from a request ----------------------------------------------------------
_SOURCES = {
    "python": [("body", r"(?:self\.)?request\.(?:json|form|data|POST|get_json\(.*\))|await request\.(?:json|form)\(\)"), ("query", r"(?:self\.)?request\.(?:args|GET|query_params)")],
    "js": [("body", r"(?:req|request|ctx\.request|ctx\.req)\.body"), ("query", r"(?:req|request|ctx|ctx\.request)\.query")],
}


def received(language: str, source: bytes, line: int, root: Node | None = None) -> dict:
    """{"supported", "body": {"keys": [{name, line, optional}], "open", "used"}, "query": the same}."""
    empty = {"supported": False, "body": {"keys": [], "open": True, "used": False}, "query": {"keys": [], "open": True, "used": False}}
    fn = _find(language, source, line, root)
    if fn is None or language not in JS | {"python"}:
        return empty
    out = {"supported": True, "body": {"keys": [], "open": False, "used": False}, "query": {"keys": [], "open": False, "used": False}}
    sources = [(k, re.compile(rf"(?:{rx})\Z", re.S)) for k, rx in _SOURCES["python" if language == "python" else "js"]]
    v = Values(language, fn)

    def note(kind: str, name: str, n: Node, optional: bool) -> None:
        box = out[kind]
        if len(box["keys"]) < MAX_KEYS and all(k["name"] != name for k in box["keys"]):
            box["keys"].append({"name": name, "line": first_line(n), "optional": optional})

    def use(kind: str, n: Node, seen: frozenset[str]) -> None:
        """One place where the whole body stands."""
        out[kind]["used"] = True
        p = n.parent
        while p is not None and p.type in _THROUGH:
            n, p = p, p.parent
        if p is None:
            return
        t = p.type
        if t in MEMBER | {"subscript", "subscript_expression"} and p.named_children[0] == n:
            up, key = p.parent, p.named_children[-1]
            if up is not None and up.type in CALLS and fld(up, "function") == p:
                args = _arguments(up)
                if text(key) in ("get", "getlist") and language == "python" and args and (name := _key(args[0])):
                    note(kind, name, p, True)
                else:
                    out[kind]["open"] = True
                return
            name = _key(key) if t not in MEMBER else text(key)
            if name:
                note(kind, name, p, False if language == "python" else _tolerant(p))
            else:
                out[kind]["open"] = True
            return
        if t in ("assignment", "variable_declarator") and fld(p, "right", "value") == n:
            left = fld(p, "left", "name")
            if left is not None and left.type == "object_pattern":
                for c in left.named_children:
                    if c.type == "shorthand_property_identifier_pattern":
                        note(kind, text(c), c, False)
                    elif c.type == "object_assignment_pattern":
                        note(kind, text(c.named_children[0]), c, True)
                    elif c.type == "pair_pattern" and _key(fld(c, "key")):
                        note(kind, _key(fld(c, "key")), c, "assignment" in fld(c, "value").type)
                    else:
                        out[kind]["open"] = True
                return
            if left is not None and left.type == "identifier" and text(left) not in seen:
                for c in v.places(text(left)):
                    if c != left:
                        use(kind, c, seen | {text(left)})
                return
        if t in ("if_statement", "not_operator", "unary_expression", "expression_statement", "comparison_operator"):
            return
        if t in ("boolean_operator", "binary_expression") and (up := p.parent) is not None and p.named_children[0] == n and (up.type in _THROUGH or up.type in ("assignment", "variable_declarator")):
            use(kind, p, seen)  # request.get_json() or {}
            return
        out[kind]["open"] = True

    for c in _walk(v.body):
        if c.type in MEMBER or c.type in CALLS or c.type in AWAIT:
            said = text(c)
            if len(said) > 200:
                continue
            for kind, rx in sources:
                if rx.match(said) and not (c.type in MEMBER and c.parent is not None and c.parent.type in CALLS and fld(c.parent, "function") == c):
                    if c.type in CALLS and c.parent is not None and c.parent.type in AWAIT:
                        continue  # counted with the await around it
                    use(kind, c, frozenset())
    return out


def _tolerant(n: Node) -> bool:
    """Whether a missing value is provided for where it is read: ``a ?? b``, ``a || b``, a condition."""
    p = n.parent
    return p is not None and (p.type == "binary_expression" and any(c.type in ("||", "??", "&&", "===", "!==", "==", "!=") for c in p.children) or "if" in p.type or p.type in ("unary_expression", "ternary_expression") or any(c.type == "optional_chain" for c in n.children))


# ---- what a request is sent with ---------------------------------------------------------------------
_OPTIONS = {"body", "headers", "params", "query", "method", "json", "data", "signal", "credentials"}


def asks(callee: str, method: str) -> bool:
    """Whether a call with this name can be the one that sends a request with this method."""
    return re.fullmatch(rf"(?:.*[.\])>])?(?:fetch|request|axios|{re.escape(method.lower()) or 'get'})", callee, re.S) is not None


def sent(language: str, source: bytes, line: int, method: str, root: Node | None = None) -> dict:
    """{"supported", "body": shape or None, "query": shape or None} for the request that is sent on a line."""
    out: dict = {"supported": False, "body": None, "query": None}
    if language not in JS | {"python"}:
        return out
    if root is None:
        tree = parse_tree(language, source)
        root = tree.root_node if tree is not None else None
    if root is None:
        return out
    fn = find_function(root, language, line) or Function(root, "", 1, root.end_point[0] + 1, root)
    v = Values(language, fn)
    calls = [c for c in _walk(fn.node) if c.type in CALLS and first_line(c) == line and asks(callee_of(c)[3], method) and _arguments(c)]
    if len(calls) != 1:  # two requests on one line: which of them is meant is not known
        return out
    call = calls[0]
    whole, args = callee_of(call)[3], _arguments(call)
    out["supported"] = True
    address = text(args[0])
    named = dict.fromkeys(re.findall(r"[?&]([\w.-]{1,60})=", address))
    if named or "?" in address:
        out["query"] = _shape(args[0], keys=[{"name": x, "line": first_line(args[0])} for x in named], open=bool(re.search(r"\?\$\{|[?&]['\"`]\s*[+.]|\?['\"`]?$", address)))
    if language == "python":
        for a in args:
            if (kw := _keyword(a)) in ("json", "data", "params"):
                out["query" if kw == "params" else "body"] = v.of(fld(a, "value"))
        return out
    options = None
    if whole.endswith("fetch"):
        options = args[1] if len(args) > 1 else None
        if options is not None:
            options = options if options.type == "object" else None
            if options is None:
                out["body"] = _shape(args[1], open=True)
                return out
            for c in options.named_children:
                if c.type == "spread_element":
                    out["body"] = out["body"] or _shape(c, open=True)
                elif c.type == "shorthand_property_identifier" and text(c) == "body":
                    out["body"] = _shape(c, open=True)
                elif c.type == "pair" and _key(fld(c, "key")) == "body":
                    value = fld(c, "value")
                    if value.type in CALLS and callee_of(value)[3] == "JSON.stringify" and _arguments(value):
                        out["body"] = v.of(_arguments(value)[0])
                    else:
                        out["body"] = _shape(value, open=True)
        return out
    second = callee_of(call)[2] in ("post", "put", "patch")
    if second and len(args) > 1:
        out["body"] = v.of(args[1])
        if not re.search(r"axios(\.\w+)?$", whole) and _OPTIONS & {k["name"] for k in out["body"]["keys"]}:
            out["body"] = _shape(args[1], open=True)  # a client of its own that takes options here
    config = args[2] if second and len(args) > 2 else args[1] if not second and len(args) > 1 else None
    if config is not None and config.type == "object":
        for c in config.named_children:
            if c.type == "pair" and _key(fld(c, "key")) == "params":
                more = v.of(fld(c, "value"))
                out["query"] = more if out["query"] is None else _join(more, out["query"])
    return out


def callback(language: str, source: bytes, line: int, said: str, root: Node | None = None) -> list[dict]:
    """What a function that is written as an argument reads from its first parameter: [{path: up to two names, line, optional}].

    ``line`` is the line of the call, ``said`` the beginning of the function as the facts about the call have it.
    """
    if language not in JS:
        return []
    if root is None:
        tree = parse_tree(language, source)
        root = tree.root_node if tree is not None else None
    fn = next((c for c in _walk(root) if c.type in ("arrow_function", "function_expression") and c.start_point[0] + 1 >= line and squash(text(c), 160) == said), None) if root is not None else None
    if fn is None:
        return []
    box = fld(fn, "parameters")
    first = fld(fn, "parameter") or next((c for c in (box.named_children if box is not None else []) if c.type != "comment"), None)
    if first is not None and first.type in ("required_parameter", "optional_parameter"):
        first = fld(first, "pattern")
    if first is None:
        return []
    if first.type == "object_pattern":
        names = [(text(c) if c.type == "shorthand_property_identifier_pattern" else _key(fld(c, "key")) if c.type == "pair_pattern" else text(c.named_children[0]) if c.type == "object_assignment_pattern" else "", c) for c in first.named_children]
        return [{"path": [x], "line": first_line(c), "optional": c.type == "object_assignment_pattern"} for x, c in names if x]
    out, name = [], text(first)
    for c in _walk(fld(fn, "body") or fn):
        if c.type != "identifier" or text(c) != name:
            continue
        path, n = [], c
        while len(path) < 2 and (p := n.parent) is not None and p.type in MEMBER | {"subscript_expression"} and p.named_children[0] == n:
            step = text(p.named_children[-1]) if p.type in MEMBER else _key(p.named_children[-1])
            if not step or p.parent is not None and p.parent.type in CALLS and fld(p.parent, "function") == p:
                break
            path.append(step)
            n = p
        if path and len(out) < 200:
            out.append({"path": path, "line": first_line(c), "optional": _tolerant(n)})
    return out


__all__ = ["LANGUAGES", "answers", "asks", "callback", "received", "sent"]

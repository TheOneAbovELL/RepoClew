"""Requests that go through a helper of the project's own: ``apiGet("/orders")``, ``this.request("POST", "/orders")``, ``api.get("/orders")``.

Two halves. While a file is read, ``note`` and ``finish`` write down three kinds of facts as wires:

- ``passes``: a function hands a parameter on as the address of a request, or as an argument of another call, with what it puts before it;
- ``asks``: a call that has an address written as text among its first arguments;
- ``client``: a variable that holds an HTTP client with a base address.

When all files are known, ``Requesters`` follows them: a function is a requester when its parameter reaches a real request, directly or
through other requesters. Only then do its ``asks`` count as requests. A name alone never makes a requester.
"""

from __future__ import annotations

import re
from dataclasses import replace
from functools import cached_property

from .model import CallRef, HttpCall, ParsedFile

LANGUAGES = {"javascript", "jsx", "typescript", "tsx", "vue", "svelte", "python", "go", "java", "kotlin", "csharp", "php", "ruby", "dart"}
VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
MOST, HOPS = 1500, 4
_PATHY = re.compile(r"(?i)^(?:api_?|request_?|relative_?|full_?)?(?:path|pathname|url|uri|endpoint|route|resource|href)$")
_CLIENT = re.compile(r"(?i)(axios|requests|httpx|http|client|session|ky|got|superagent|\$http|rest|conn|connection|guzzle)$")
_SENDS = re.compile(r"^(fetch|\$fetch|ofetch|axios|ky|got|request|NewRequest|NewRequestWithContext|urlopen|GetAsync|PostAsync|PutAsync|DeleteAsync|PatchAsync|GetFromJsonAsync|PostAsJsonAsync|PutAsJsonAsync|open|exchange|getForObject|getForEntity|postForObject|postForEntity)$")
_NO = re.compile(r"^(join|startsWith|startswith|endsWith|includes|replace|replaceAll|split|test|it|describe|expect|push|require|import|redirect|navigate|log|error|warn|info|debug|resolve|Error|assert\w*|print\w*|format|match|equal|toBe|toEqual|use|mount|include|Join|Println|Printf|Sprintf|HandleFunc|Handle|exists|readFile\w*|writeFile\w*|mkdir\w*)$")
_ADDRESS = re.compile(r"^(?:/(?!/)[\w\-{}$.:/~?=&%\[\]()'\"]*|(?:\$\{|\{)[\w.()\[\]$]+\}/\S*)$")
_RELATIVE = re.compile(r"^[a-z][\w-]*(?:/(?:[\w.-]+|\{[\w.()\[\]$]+\}))*$")  # get("users/login"): only for names that say that they send something
_ASKING = re.compile(r"^(?:get|post|put|patch|delete|del|remove|query|update|request|send|call|api\w*|\w*(?:Request|Fetch|Get|Post|Put|Patch|Delete))$")
_FIELD = re.compile(r"(?:^\{|,)\s*(url|uri|path|endpoint|route)\s*(?::\s*([^,\n}]+)|(?=[,}]))")
_HOLE = re.compile(r"\$?\{([^{}]*)\}")
_JS_CLIENT = re.compile(r"(?:\b|\.)([A-Za-z_$][\w$]*)\s*(?::[^=\n]{1,60})?=\s*(?:axios|ky|got|ofetch|\$fetch|wretch)\s*\.?\s*(?:create|extend|instance)?\s*\(\s*\{[^{}]{0,600}?\b(?:baseURL|baseUrl|prefixUrl|prefix)\s*:\s*([^,\n}]+)")
_PY_CLIENT = re.compile(r"(?:\b|\.)([A-Za-z_]\w*)\s*(?::[^=\n]{1,60})?=\s*(?:httpx\.)?(?:Async)?Client\([^()]{0,400}?\bbase_url\s*=\s*([^,)\n]+)")


def _text(node: object, text) -> str:  # noqa: ANN001
    return text(node)[:400] if node.end_byte - node.start_byte <= 400 else ""


def note(out: ParsedFile, ref: CallRef, args, text) -> None:  # noqa: ANN001
    """Remember the first arguments of a call that can belong to a request. ``finish`` decides."""
    if out.language not in LANGUAGES or _NO.match(ref.name) and ref.name != "open":
        return
    items = [_text(a, text).strip() for a in args.named_children if "comment" not in a.type][:4]
    if not any(items):
        return
    whole = text(args)[:1500] if args.end_byte - args.start_byte < 6000 else ""
    kept = out.__dict__.setdefault("_calls_with_arguments", [])
    if len(kept) < 20_000:
        kept.append((ref, items, whole))


def _parts(expression: str) -> str:
    """An address that is put together, as one template: ``BASE + "/x/" + id`` and ``f"{BASE}/x/{id}"`` become ``{BASE}/x/{id}``."""
    e = expression.strip()
    if m := re.match(r"^(?:new URL|urljoin|urllib\.parse\.urljoin|Uri\.parse|URI|URI\.create|Uri\.https?)\((.*)\)(?:\.\w+(?:\(\))?)?$", e, re.S):
        inner = [x.strip() for x in m[1].split(",")][:2]
        if len(inner) == 2:
            inner = inner[::-1] if e.startswith("new URL") else inner
            return _parts(inner[0]).rstrip("/") + _parts(inner[1])
        e = inner[0]
    if m := re.match(r"""^(?:fmt\.)?(?:Sprintf|String\.format)\(\s*["'`]([^"'`]*)["'`]\s*,(.*)\)$""", e, re.S):
        given = iter(x.strip() for x in m[2].split(","))
        return re.sub(r"%[svd]", lambda _: "{" + next(given, "value") + "}", m[1])
    if m := re.fullmatch(r"""[$@rbfuRBFU]*(["'`])((?:(?!\1).)*)\1""", e, re.S):
        inner = m[2]
        if out := re.sub(r"\$\{?(?:this->)?(\w+)\}?", r"{\1}", inner) if m[1] == '"' and "$" in inner and "{" not in inner.replace("${", "") else "":
            return out
        return re.sub(r"#\{([^{}]*)\}", r"{\1}", inner).replace("${", "{")
    pieces = re.split(r"\s\+\s|\+(?=[\"'`\w$])|\s\.\s(?=[\"'$])", e)
    if len(pieces) > 1:
        return "".join(_parts(p) for p in pieces[:10])
    return "{" + (re.sub(r"\?\?.*|\|\|.*", "", e).strip().strip("()") if len(e) < 80 else "value") + "}"


def _around(template: str, name: str) -> tuple[str, str] | None:
    """(what holds the base address, text before the parameter) when the template is a base, text and then the parameter."""
    holes = list(_HOLE.finditer(template))
    at = next((h for h in holes if re.match(rf"\$?@?{re.escape(name)}(?:\.(?:replace|trim\w*|strip|lstrip|toString|startsWith)\b.*|!)?$", h[1].strip())), None)
    if at is None:
        return None
    before = template[:at.start()]
    base = ""
    if m := re.match(r"^\$?\{([^{}]*)\}", before):
        base, before = m[1].strip(), before[m.end():]
    if "{" in before or not re.fullmatch(r"(?:https?://[\w.:\-]+)?[\w\-./]*", before):
        return None
    return base, before


def _params(out: ParsedFile, i: int) -> list[str]:
    names, taken = [], []
    for p in out.symbols[i].params:
        m = re.search(r"[A-Za-z_]\w*", re.split(r"[:=]", p, maxsplit=1)[0] if out.language not in ("java", "csharp", "dart", "go") else p)
        name = m[0] if m else ""
        if out.language in ("java", "csharp", "dart"):
            found = re.findall(r"\w+", re.split(r"=", p, maxsplit=1)[0])
            name = found[-1] if found else ""
        if p.lstrip()[:1] == "{" and out.language in ("javascript", "jsx", "typescript", "tsx"):  # function send({ method, path })
            name = "{}"
            taken += [f"{len(names)}.{x}" for x in re.findall(r"[{,]\s*(\w+)\s*(?=[,}=])", p)]
        names.append(name)
    return (names[1:] if names[:1] in (["self"], ["cls"]) else names) + taken


def _method(items: list[str], whole: str, name: str, params: list[str]) -> str:
    """The method of a request: as text, ``@n`` for the parameter that holds it, or empty when nothing says so."""
    if (low := name.lower()) in VERBS or (low := re.sub(r"(fromjson|asjson|forobject|forentity)?(async)?$", "", low)) in VERBS:
        return low.upper()
    for x in items[:3]:
        if m := re.fullmatch(r"""["'`](GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|get|post|put|patch|delete)["'`]""", x):
            return m[1].upper()
        if m := re.fullmatch(r"(?:http|HttpMethod|Method)\.(?:Method)?(Get|Post|Put|Patch|Delete|GET|POST|PUT|PATCH|DELETE)", x):
            return m[1].upper()
        if x.lstrip("$@") in params and re.fullmatch(r"(?i)(http_?)?(method|verb)", x.lstrip("$@")):
            return f"@{params.index(x.lstrip('$@'))}"
    if m := re.search(r"""\bmethod["']?\s*[:=]\s*(?:["'`](\w+)["'`]|(\w+))""", whole):
        return m[1].upper() if m[1] else f"@{params.index(m[2])}" if m[2] in params else ""
    if re.search(r"\{[^{}]*\bmethod\s*[,}]", whole) and "method" in params:
        return f"@{params.index('method')}"
    return ""


def finish(out: ParsedFile, lines: list[str]) -> None:
    kept = out.__dict__.pop("_calls_with_arguments", [])
    routes = {e.line for e in out.endpoints}
    n = 0
    params_of: dict[int, list[str]] = {}
    for ref, items, whole in kept:
        if n >= MOST:
            break
        if ref.caller is not None:
            params = params_of.setdefault(ref.caller, _params(out, ref.caller))
            if any(_PATHY.match(p.partition(".")[2] or p) for p in params):
                n += _passes(out, ref, items, whole, params, lines)
        if ref.line in routes:
            continue
        for at, x in enumerate(items[:3]):
            key = ""
            if x[:1] == "{" and (m := _FIELD.search(whole if at == 0 else x)) and m[2]:  # request({ url: "/orders" })
                key, x = m[1], m[2].strip()
            if x[:1] in "\"'`f$@rbu" and re.match(r"""^[$@rbfu]*["'`]""", x) and ((_ADDRESS.match(t := _parts(x)) or _ASKING.match(ref.name) and _RELATIVE.match(t)) and " " not in t):
                out.wires.append({"kind": "asks", "name": ref.name, "line": ref.line, "at": at, "path": t[:300], "method": _method(items, whole, "", []), "on": ref.receiver} | ({"key": key} if key else {}))
                n += 1
                break
    if out.language in ("python", "javascript", "jsx", "typescript", "tsx", "vue", "svelte"):
        decoded = "\n".join(lines)
        for m in (_PY_CLIENT if out.language == "python" else _JS_CLIENT).finditer(decoded):
            t = _parts(m[2].strip())
            if (at := re.match(r"^\{([^{}]*)\}([\w\-./]*)$", t)) or (at := re.match(r"^()((?:https?://[\w.:\-]+)?[\w\-./]*)$", t)):
                out.wires.append({"kind": "client", "on": m[1], "line": decoded.count("\n", 0, m.start()) + 1, "base": at[1].strip(), "prefix": at[2]})


def _passes(out: ParsedFile, ref: CallRef, items: list[str], whole: str, params: list[str], lines: list[str]) -> int:
    client = bool(_SENDS.match(ref.name) or ref.name.lower() in VERBS and _CLIENT.search(ref.receiver.rstrip("()")))
    if ref.name == "open" and not (len(items) > 1 and _method(items[:1], "", "", params)):  # xhr.open(method, url)
        client = False
    options = _FIELD.search(whole.lstrip("(").lstrip()) if items and items[0][:1] == "{" else None
    key = options[1] if options and not client else ""
    for at, x in enumerate([options[2] or options[1]] if options else items[:4]):
        if not x or len(x) > 300:
            continue
        if m := re.match(r"^[^?\"'`]{1,80}\?(?![?.])(.+?)\s:\s*(.+)$", x, re.S):  # slug ? `${resource}/${slug}` : resource
            x = m[2] if re.fullmatch(r"[\w$]+", m[2].strip()) else m[1]
        template = _parts(x)
        hole = re.fullmatch(r"\$?\{(\$?\w+)(?:\.(?:toString\(\)|href))?\}", template)
        if hole and hole[1].lstrip("$") not in params:  # const url = `${BASE}${path}`; fetch(url)
            first = out.symbols[ref.caller].start_line
            said = [m[1] for ln in lines[first - 1:ref.line] if len(ln) < 400 and (m := re.search(rf"(?<![\w.]){re.escape(hole[1])}\s*(?::[^=\n]{{1,40}})?:?=(?!=)\s*(.+?);?\s*$", ln))]
            if said and (m := re.match(r"^[^?\"'`]{1,80}\?(?![?.])(.+?)\s:\s*(.+)$", said[-1])):
                said = [m[2] if re.fullmatch(r"[\w$]+", m[2].strip()) else m[1]]
            template = _parts(said[-1]) if said else ""
        for k, p in enumerate(params):
            place, _, field_ = p.partition(".")
            if _PATHY.match(field_ or p) and (found := _around(template, field_ or p)):
                out.wires.append(({"key": field_} if field_ else {}) | ({"atkey": key} if key else {}) | {"kind": "passes", "symbol": ref.caller, "param": int(place) if field_ else k, "base": found[0][:80], "prefix": found[1], "method": _method(items, whole, ref.name if client else "", params), "client": client,
                                  "name": ref.name, "on": ref.receiver, "at": at, "line": ref.line})
                return 1
    return 0


def _join(first: str, then: str) -> str:
    return first.rstrip("/") + "/" + then.lstrip("/") if first and then else first or then


class Requesters:
    """Which functions send requests for others, and which requests go through them."""

    def __init__(self, linker) -> None:  # noqa: ANN001
        self.l = linker
        self.code = {p: pf for p, pf in linker.code.items() if any(w["kind"] in ("passes", "client") for w in pf.wires)}

    @cached_property
    def clients(self) -> dict[tuple[str, str], dict]:
        return {(p, w["on"]): w for p, pf in self.code.items() for w in pf.wires if w["kind"] == "client"}

    @cached_property
    def known(self) -> dict[tuple[str, int], dict]:
        """function -> {param, base, prefix, method}"""
        out: dict[tuple[str, int], dict] = {}
        waiting = []
        for p, pf in self.code.items():
            for w in pf.wires:
                if w["kind"] == "passes" and w["client"]:
                    more = self._client(p, w["on"]) if not w["base"] else None
                    out.setdefault((p, w["symbol"]), {"param": w["param"], "method": w["method"], "base": w["base"] or (more or {}).get("base", ""), "prefix": _join((more or {}).get("prefix", ""), w["prefix"]), "home": p, "key": w.get("key", "")})
                elif w["kind"] == "passes":
                    waiting.append((p, w))
        for _ in range(HOPS):
            names = {self.l.sym(r).name for r in out}
            new = {}
            for p, w in waiting:
                key = p, w["symbol"]
                if key in out or key in new or w["name"] not in names:
                    continue
                to = self._called(p, w)
                if to in out and to != key and out[to]["param"] == w["at"] and out[to]["key"] == w.get("atkey", ""):
                    inner = out[to]
                    method = inner["method"] if inner["method"][:1] != "@" else w["method"]
                    new[key] = {"param": w["param"], "method": w["method"] or method, "base": inner["base"] or w["base"], "prefix": _join(inner["prefix"], w["prefix"]), "home": inner["home"], "key": w.get("key", "")}
            if not new:
                break
            out |= new
        return out

    def _called(self, path: str, w: dict) -> tuple[str, int] | None:
        """The function that a noted call reaches. Not when it is only a guess from the name."""
        c = next((c for c in self.l.files[path].calls if c.line == w["line"] and c.name == w["name"] and c.receiver == w["on"]), None)
        res = self.l.resolve_call(path, c) if c is not None else None
        return res[0] if res and res[1] >= 0.7 else None

    def _client(self, path: str, receiver: str) -> dict | None:
        name = re.sub(r"^(?:this|self|\$this)(?:\.|->)", "", receiver).rstrip("()")
        if not re.fullmatch(r"[\w$]+", name) or not self.clients:
            return None
        if hit := self.clients.get((path, name)):
            return hit
        home = self.l._router(path, name) if name in self.l.bindings.get(path, {}) else None
        return self.clients.get((home[0], home[1])) if home else None

    def of(self, path: str, pf: ParsedFile) -> list[HttpCall]:
        """All requests of a file: those that the file sends itself, and those through helpers."""
        from .frameworks import norm_path  # that module uses this one while files are read

        out, through = [], {}
        names = self._names
        for w in pf.wires if names else ():
            if w["kind"] == "asks" and w["name"] in names and (to := self._called(path, w)) in self.known and self.known[to]["param"] == w["at"] and self.known[to]["key"] == w.get("key", ""):
                r = self.known[to]
                caller = next((c.caller for c in pf.calls if c.line == w["line"] and c.name == w["name"]), None)
                base, route = r["base"], w["path"]
                if m := re.match(r"^\$?\{([^{}]*)\}(?=/)", route):
                    base, route = base or m[1], route[m.end():]
                full = re.sub(r"\{[^{}]*\}", "{}", _join(r["prefix"], route))
                method = w["method"] or (r["method"] if r["method"][:1] != "@" else "") or "GET"
                through[w["line"]] = HttpCall(method, full if full.startswith("http") else norm_path(full), w["line"], caller, base)
        inside = {(w["line"]) for w in pf.wires if w["kind"] == "passes" and (path, w["symbol"]) in self.known}
        for h in pf.http_calls:
            if h.line in through or h.line in inside:
                continue
            if not h.base and self.clients and not h.path.startswith("http"):
                c = next((c for c in pf.calls if c.line == h.line and c.receiver and c.name.lower() in VERBS | {"request"}), None)
                if c is not None and (client := self._client(path, c.receiver)):
                    full = _join(client["prefix"], h.path)
                    h = replace(h, path=full if full.startswith("http") else norm_path(full), base=client["base"])
            out.append(h)
        return sorted([*out, *through.values()], key=lambda h: h.line)

    @cached_property
    def _names(self) -> set[str]:
        return {self.l.sym(r).name for r in self.known}

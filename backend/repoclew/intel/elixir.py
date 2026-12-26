"""Elixir: modules, functions and pipes, with Phoenix routers, Ecto schemas and plugs.

In Elixir a definition is a call of a macro, so the file is read here and not by the general extractor. A module is known
by the last word of its name, as aliases make it known in the source; the whole name is in ``meta["module"]``.
"""

from __future__ import annotations

import re

from .model import CallRef, EndpointRef, ImportRef, ParsedFile, Symbol

MAX_NODES = 400_000
_DEFINES = {"def", "defp", "defmacro", "defmacrop", "defguard", "defguardp", "defdelegate"}
_SPECIAL = _DEFINES | {"defmodule", "defprotocol", "defimpl", "defstruct", "defexception", "if", "unless", "case", "cond", "with", "for", "fn", "quote", "unquote", "receive", "try", "raise", "throw", "super",
                       "and", "or", "not", "in", "when", "alias", "import", "require", "use", "is_nil", "is_binary", "is_integer", "is_list", "is_map", "is_atom", "is_function", "is_number", "sigil_w", "spawn", "send", "self",
                       "to_string", "inspect", "length", "hd", "tl", "elem", "put_in", "get_in", "update_in", "reraise", "exit", "div", "rem", "abs", "max", "min", "round", "trunc", "tuple_size", "map_size", "byte_size", "apply", "struct", "struct!"}
_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "match", "forward", "live", "resources", "resource"}
_ACTIONS = [("GET", "", "index"), ("GET", "/new", "new"), ("POST", "", "create"), ("GET", "/:id", "show"), ("GET", "/:id/edit", "edit"), ("PUT", "/:id", "update"), ("DELETE", "/:id", "delete")]
_READS = {"get", "get!", "get_by", "get_by!", "all", "one", "one!", "aggregate", "exists?", "stream", "preload", "reload"}
_WRITES = {"insert", "insert!", "update", "update!", "delete", "delete!", "insert_or_update", "insert_or_update!", "insert_all", "update_all", "delete_all"}


def _say(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def _line(n) -> int:  # noqa: ANN001
    return n.start_point[0] + 1


def _callee(n) -> str:  # noqa: ANN001
    t = n.child_by_field_name("target") or (n.named_children[0] if n.named_children else None)
    return _say(t) if t is not None and t.type == "identifier" else ""


def _args(n) -> list:  # noqa: ANN001
    box = next((c for c in n.named_children if c.type == "arguments"), None)
    return [c for c in box.named_children if c.type != "comment"] if box is not None else []


def _block(n):  # noqa: ANN001, ANN202
    return next((c for c in n.named_children if c.type == "do_block"), None)


def _options(args: list) -> dict[str, object]:
    """``except: [:new], as: X`` at the end of the arguments."""
    out = {}
    for a in args:
        for p in a.named_children if a.type == "keywords" else ():
            if p.type == "pair" and len(p.named_children) == 2:
                out[_say(p.named_children[0]).strip().rstrip(":").strip()] = p.named_children[1]
    return out


def _string(n) -> str | None:  # noqa: ANN001
    return "".join(_say(c) for c in n.named_children if c.type == "quoted_content") if n is not None and n.type == "string" and not any(c.type == "interpolation" for c in n.named_children) else None


class _Reader:
    def __init__(self, source: bytes, root):  # noqa: ANN001
        self.src, self.root, self.left = source, root, MAX_NODES
        self.out = ParsedFile(language="elixir", parsed=True, has_errors=bool(root.has_error))
        self.known: dict[str, str] = {}  # what a short name stands for: Blog -> RealWorld.Blog
        self.said: set[str] = set()

    # -- names of modules
    def full(self, name: str) -> str:
        head, _, rest = name.partition(".")
        return f"{self.known.get(head, head)}{'.' + rest if rest else ''}"

    def short(self, name: str, line: int) -> str:
        """The name to look a module up by, after making sure that the file says where it comes from."""
        full = self.full(name)
        last = full.rsplit(".", 1)[-1]
        if full not in self.said:
            self.said.add(full)
            taken = any(last in i.aliases for i in self.out.imports)
            self.out.imports.append(ImportRef(full, [last], {} if taken else {last: last}, line))
        return last

    def alias(self, n) -> None:  # noqa: ANN001
        args = _args(n)
        if not args:
            return
        kind, whole, options = _callee(n), _say(args[0]), _options(args)
        names = [f"{m[1]}.{x.strip()}" for x in m[2].split(",") if x.strip()] if (m := re.fullmatch(r"([\w.]+)\.\{([^}]*)\}", whole, re.S)) else [whole]
        for name in names:
            if not re.fullmatch(r"[A-Z][\w.]*", name):
                continue
            full = self.full(name)
            last = full.rsplit(".", 1)[-1]
            if kind == "alias":
                self.known[_say(options["as"]) if "as" in options else last] = full
            self.said.add(full)
            self.out.imports.append(ImportRef(full, ["*"] if kind in ("import", "use") else [last], {last: last}, _line(n)))

    # -- definitions
    def module(self, n, outer: str, parent: int | None) -> None:  # noqa: ANN001
        args, body, word = _args(n), _block(n), _callee(n)
        if not args or body is None:
            return
        name = _say(args[0])
        if word == "defimpl":
            target = _options(args).get("for")
            name = f"{name}.{_say(target)}" if target is not None else name
        full = f"{outer}.{name}" if outer and word != "defimpl" else name
        last = full.rsplit(".", 1)[-1]
        self.known.setdefault(last, full)
        self.said.add(full)
        i = self.add(n, last, "protocol" if word == "defprotocol" else "module", parent, f"{word} {full}", {"module": full})
        if parent is None and not self.out.package:
            self.out.package = full.rpartition(".")[0]
        self.body(body, full, i)

    def add(self, n, name: str, kind: str, parent: int | None, signature: str, meta: dict | None = None, params: list[str] | None = None, exported: bool = True) -> int:  # noqa: ANN001
        self.out.symbols.append(Symbol(name, kind, _line(n), n.end_point[0] + 1, signature=re.sub(r"\s+", " ", signature)[:300], doc=self.doc, parent=parent, exported=exported, name_line=_line(n), meta=meta or {}, params=params or []))
        self.doc = ""
        return len(self.out.symbols) - 1

    doc = ""

    def body(self, box, full: str, me: int) -> None:  # noqa: ANN001
        last: tuple[str, int, int] | None = None  # clauses of one function stand together
        router = False
        for c in box.named_children:
            word = _callee(c) if c.type == "call" else ""
            if c.type == "unary_operator" and _say(c)[:1] == "@":
                inner = next((x for x in c.named_children if x.type == "call"), None)
                what = _callee(inner) if inner is not None else ""
                if what in ("doc", "moduledoc") and (text := _args(inner)):
                    said = _string(text[0]) or re.sub(r'^~[sS]"""|"""$|^~[sS]"|"$', "", _say(text[0])) if text[0].type != "boolean" else ""
                    said = re.sub(r"^[ \t]+", "", said or "", flags=re.M).strip()[:4000]
                    if what == "moduledoc":
                        self.out.symbols[me].doc = said
                    else:
                        self.doc = said
                elif inner is not None:
                    self.walk(inner, me)
                continue
            if word in ("defmodule", "defprotocol", "defimpl"):
                self.module(c, full, me)
            elif word in _DEFINES:
                last = self.function(c, word, me, last)
                continue
            elif word in ("alias", "import", "require", "use"):
                self.alias(c)
                if word == "use" and re.search(r":router\b|\bPhoenix\.Router\b|\bPlug\.Router\b", _say(c)):
                    router = True
                if word == "use" and re.match(r"use\s*\(?\s*Application\b", _say(c)):
                    self.out.flags.append("application")
            elif word in ("schema", "embedded_schema"):
                self.schema(c, me)
            elif word == "plug":
                self.plug(c, me)
            elif word in ("defstruct", "defexception"):
                names = re.findall(r"(?:^|[\[,{(\s]):?(\w+)(?=\s*[:,\])}]|$)", _say(c).split(word, 1)[1][:2000])
                self.out.symbols[me].meta.setdefault("attrs", []).extend({"name": x, "type": "", "line": _line(c)} for x in dict.fromkeys(names) if x != "nil")
            elif word in ("test", "describe", "setup") and _block(c) is not None:
                self.test(c, word, me)
            elif router:
                self.route(c, "", "", [], me)
            else:
                self.walk(c, me)
            last = None
            self.doc = "" if word else self.doc

    def test(self, c, word: str, me: int) -> None:  # noqa: ANN001
        if word == "describe":
            for x in _block(c).named_children:
                if x.type == "call" and _callee(x) in ("test", "setup") and _block(x) is not None:
                    self.test(x, _callee(x), me)
            return
        said = _string(_args(c)[0]) if _args(c) else None
        i = self.add(c, f"test {said}"[:120] if said else word, "function", me, _say(c).split("\n", 1)[0])
        self.walk(_block(c), i)

    def function(self, n, word: str, me: int, last: tuple | None) -> tuple | None:  # noqa: ANN001
        args = _args(n)
        if not args:
            return None
        head = args[0]
        if head.type == "binary_operator" and head.named_children and re.search(r"\bwhen\b", _say(head)):
            head = head.named_children[0]
        name = _callee(head) if head.type == "call" else _say(head) if head.type == "identifier" else ""
        if not name:
            return None
        given = _args(head) if head.type == "call" else []
        if last and last[:2] == (name, len(given)):
            i = last[2]
            self.out.symbols[i].end_line = n.end_point[0] + 1
        else:
            params = [m[-1] if (m := re.findall(r"\b([a-z_]\w*)\b(?=\s*(?:\\\\.*)?$)", _say(p))) else re.sub(r"\s+", " ", _say(p))[:60] for p in given]
            types = {p: m[1].rsplit(".", 1)[-1] for p, raw in zip(params, map(_say, given), strict=True) if (m := re.search(r"%([A-Z][\w.]*)\{", raw))}
            i = self.add(n, name, "function", me, _say(n).split(" do\n", 1)[0].split("\n", 1)[0], {"types": types, "sure": sorted(types)} if types else {}, params, not word.endswith("p"))
        for p in given:
            self.walk(p, i)
        if (short := _options(args).get("do")) is not None:
            self.walk(short, i)
        if word == "defdelegate" and (to := _options(args).get("to")) is not None:
            other = _options(args).get("as")
            self.out.calls.append(CallRef(_say(other).lstrip(":") if other is not None else name, _line(n), self.short(_say(to), _line(n)), i, "call", argc=len(given), via="."))
        if (b := _block(n)) is not None:
            self.walk(b, i)
        return name, len(given), i

    def schema(self, n, me: int) -> None:  # noqa: ANN001
        table, fields, refs = _string(_args(n)[0]) if _args(n) else "", [], []
        for c in _block(n).named_children if _block(n) is not None else ():
            word, args = _callee(c) if c.type == "call" else "", _args(c) if c.type == "call" else []
            if word == "field" and args:
                fields.append({"name": _say(args[0]).lstrip(":"), "type": _say(args[1]).lstrip(":")[:60] if len(args) > 1 else "string"})
            elif word in ("belongs_to", "has_many", "has_one", "many_to_many", "embeds_one", "embeds_many") and len(args) > 1 and re.fullmatch(r"[A-Z][\w.]*", _say(args[1])):
                refs.append(self.short(_say(args[1]), _line(c)))
                fields.append({"name": _say(args[0]).lstrip(":"), "type": refs[-1]})
            elif word == "timestamps":
                fields += [{"name": "inserted_at", "type": "naive_datetime"}, {"name": "updated_at", "type": "naive_datetime"}]
        s = self.out.symbols[me]
        s.meta.update(model=True, table=table or s.name, fields=fields[:60], refs=[r for r in dict.fromkeys(refs) if r != s.name])

    # -- what a function does
    def walk(self, n, owner: int | None) -> None:  # noqa: ANN001
        stack = [n]
        while stack and self.left > 0:
            self.left -= 1
            c = stack.pop()
            if c.type == "call":
                self.call(c, owner)
                if _callee(c) in ("alias", "import", "require"):
                    self.alias(c)
                    continue
            elif c.type == "struct" and (m := re.match(r"[A-Z][\w.]*", _say(c))):
                self.out.calls.append(CallRef(self.short(m[0], _line(c)), _line(c), "", owner, "type"))
            elif c.type == "unary_operator" and (m := re.fullmatch(r"&(?:([A-Z][\w.]*)\.)?([a-z_]\w*[?!]?)/\d+", _say(c)[:200])):  # &Blog.feed/1
                self.out.calls.append(CallRef(m[2], _line(c), self.short(m[1], _line(c)) if m[1] else "", owner, "methodref", via="." if m[1] else ""))
            stack.extend(reversed(c.named_children))

    def call(self, c, owner: int | None) -> None:  # noqa: ANN001
        t, args = c.named_children[0] if c.named_children else None, _args(c)
        line, piped = _line(c), c.parent is not None and c.parent.type == "binary_operator" and "|>" in _say(c.parent)[: c.start_byte - c.parent.start_byte + 1] and c.parent.named_children[-1] == c
        count = len(args) + piped
        if t is None:
            return
        if t.type == "dot":
            left, name = t.named_children[0], _say(t.named_children[-1]) if len(t.named_children) > 1 else ""
            recv = _say(left)
            if left.type == "alias" and name:
                short = self.short(recv, line)
                self.out.calls.append(CallRef(name, line, short, owner, "call", argc=count, via="."))
                if short == "Repo" and name in _READS | _WRITES:
                    how = "reads" if name in _READS else "writes"
                    seen = [_say(a) for a in args[:1]] + ([_say(c.parent.named_children[0])[:200]] if piped else [])
                    for x in seen:
                        if m := re.match(r"%?([A-Z][\w.]*)(?:\{|$|\s)", x):
                            self.out.calls.append(CallRef(self.short(m[1], line), line, how, owner, "sql"))
            elif name and re.fullmatch(r"[a-z_]\w*", recv):
                self.out.calls.append(CallRef(name, line, recv, owner, "call", argc=count, via="."))
        elif t.type == "identifier" and (name := _say(t)) not in _SPECIAL:
            if name in ("from", "join") and args and (m := re.search(r"\bin\s+([A-Z][\w.]*)", _say(args[0])[:200])):
                self.out.calls.append(CallRef(self.short(m[1], line), line, "reads", owner, "sql"))
            elif c.named_child_count > 1 or piped:
                self.out.calls.append(CallRef(name, line, "", owner, "call", argc=count))

    # -- Phoenix
    def plug(self, n, me: int) -> None:  # noqa: ANN001
        args = _args(n)
        if not args:
            return
        first = args[0]
        only: list[str] = []
        if first.type == "binary_operator" and (m := re.search(r"\bwhen\s+action\s+in\s+\[([^\]]*)\]|\bwhen\s+action\s*==\s*:(\w+)", _say(n))):
            only = re.findall(r":(\w+[?!]?)", m[1] or f":{m[2]}")
            first = first.named_children[0]
        elif m := re.search(r"\bwhen\s+action\s+(not\s+)?in\s+\[([^\]]*)\]", _say(n)):
            names = re.findall(r":(\w+[?!]?)", m[2])
            only = names if not m[1] else [a for _, _, a in _ACTIONS if a not in names]
        name = _say(first).lstrip(":")
        if re.fullmatch(r"[\w.?!]+", name):
            self.out.wires.append({"kind": "guard", "line": _line(n), "names": [self.short(name, _line(n)) if name[:1].isupper() else name], "scope": "class", "how": "plug", "symbol": me, "only": only, "skip": []})

    def route(self, c, prefix: str, space: str, inside: list[str], me: int) -> None:  # noqa: ANN001
        word, args = _callee(c) if c.type == "call" else "", _args(c) if c.type == "call" else []
        if word == "pipeline" and args and _block(c) is not None:
            names = [_say(_args(x)[0]).lstrip(":") for x in _block(c).named_children if x.type == "call" and _callee(x) == "plug" and _args(x)]
            self.pipelines[_say(args[0]).lstrip(":")] = [(self.short(x, _line(c)) if x[:1].isupper() else x) for x in names if re.fullmatch(r"[\w.?!]+", x)]
            return
        options = _options(args)
        if word in ("scope", "live_session") and _block(c) is not None:
            path = _string(args[0]) if args else None
            if path is None and "path" in options:
                path = _string(options["path"])
            named = next((_say(a) for a in args if a.type == "alias"), _say(options["alias"]) if "alias" in options else "")
            here = "/".join(x.strip("/") for x in (prefix, path or "") if x.strip("/")) if word == "scope" else prefix
            for x in _block(c).named_children:
                if x.type == "call" and _callee(x) == "pipe_through":
                    for name in re.findall(r":(\w+)", _say(x)):
                        if found := self.pipelines.get(name):
                            self.out.wires.append({"kind": "guard", "line": _line(x), "names": found[:20], "scope": "lines", "how": f"pipeline {name}", "first": _line(c), "last": c.end_point[0] + 1})
                        elif name:
                            self.out.wires.append({"kind": "guard", "line": _line(x), "names": [name], "scope": "lines", "how": "pipe_through", "first": _line(c), "last": c.end_point[0] + 1})
                else:
                    self.route(x, here, ".".join(y for y in (space, named) if y) if word == "scope" else space, inside, me)
            return
        path = _string(args[0]) if word in _VERBS and args else None
        if path is None:
            if c.type == "call" and word not in ("pipe_through",):
                self.walk(c, me)
            return
        target = next((_say(a) for a in args[1:] if a.type == "alias"), "")
        name = target.rsplit(".", 1)[-1]
        if target:
            self.short(f"{space}.{target}" if space and target.split(".")[0] not in self.known else target, _line(c))
        nest = [f"{{{x}_id}}" for x in inside[-1:]]
        whole = "/" + "/".join(x.strip("/") for x in (prefix, *nest, path) if x.strip("/"))
        line = _line(c)
        if word in ("resources", "resource"):
            only, skip = (set(re.findall(r":(\w+)", _say(options[k]))) if k in options else set() for k in ("only", "except"))
            key = m[1] if "param" in options and (m := re.search(r"(\w+)", _say(options["param"]))) else "id"
            single = word == "resource" or "singleton" in options
            for method, tail, action in _ACTIONS:
                if only and action not in only or action in skip or single and action == "index":
                    continue
                at = whole + (tail.replace("/:id", "") if single else tail.replace(":id", f"{{{key}}}"))
                self.out.endpoints.append(EndpointRef(method, at, line, f"{name}.{action}", "Phoenix", "", None))
            if (b := _block(c)) is not None:
                one = path.strip("/").split("/")[-1]
                for x in b.named_children:
                    self.route(x, whole, space, [*inside, one.removesuffix("ies") + "y" if one.endswith("ies") else one.removesuffix("s")], me)
            return
        atoms = [_say(a).lstrip(":") for a in args[1:] if a.type == "atom"]
        if word == "live":
            self.out.endpoints.append(EndpointRef("GET", whole, line, f"{name}.mount" if name else "", "Phoenix LiveView page", "", None))
        elif word == "forward":
            self.out.endpoints.append(EndpointRef("ANY", whole, line, name, "Phoenix", "", None))
        elif word == "match":
            self.out.endpoints.append(EndpointRef("ANY", whole, line, f"{name}.{atoms[-1]}" if atoms else name, "Phoenix", "", None))
        elif target or _block(c) is not None:
            self.out.endpoints.append(EndpointRef(word.upper(), whole, line, f"{name}.{atoms[-1]}" if atoms and name else name, "Phoenix" if target else "Plug", "", None))
            if _block(c) is not None:
                self.walk(_block(c), me)

    def run(self) -> ParsedFile:
        self.pipelines: dict[str, list[str]] = {}
        for c in self.root.named_children:
            word = _callee(c) if c.type == "call" else ""
            if word in ("defmodule", "defprotocol", "defimpl"):
                self.module(c, "", None)
            elif word in ("alias", "import", "require", "use"):
                self.alias(c)
            elif word not in ("",):
                self.walk(c, None)
        return self.out


def read(source: bytes, root) -> ParsedFile:  # noqa: ANN001
    return _Reader(source, root).run()

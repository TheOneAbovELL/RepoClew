"""Solidity: contracts, interfaces and libraries, what they inherit, and which functions, modifiers and events they use.

The grammar gives calls and arguments a shape of their own, so the file is read here and not by the general extractor.
"""

from __future__ import annotations

import re

from .model import CallRef, ImportRef, ParsedFile, Symbol

MAX_NODES = 400_000
_TYPES = {"contract_declaration": "class", "interface_declaration": "interface", "library_declaration": "class"}
_SMALL = {"struct_declaration": "struct", "enum_declaration": "enum", "event_definition": "event", "error_declaration": "event"}
_CALL = re.compile(r"^((?:[\w$]+(?:\([^()]*\)|\[[^\]]*\])?\s*\.\s*)*)([A-Za-z_$][\w$]*)\s*(?:\{[^{}]*\}\s*)?\(", re.S)
_OWN = {"require", "assert", "revert", "keccak256", "sha256", "ripemd160", "ecrecover", "addmod", "mulmod", "selfdestruct", "blockhash", "gasleft", "type", "payable", "address", "bytes", "string", "bool", "abi", "new", "unchecked", "blobhash"}
_PRIMITIVE = re.compile(r"^(?:u?int\d*|bytes\d*|address|bool|string|byte|fixed|ufixed|mapping|function|payable)$")


def _say(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def _line(n) -> int:  # noqa: ANN001
    return n.start_point[0] + 1


def _named(n) -> str:  # noqa: ANN001
    return next((_say(c) for c in n.named_children if c.type == "identifier"), "")


def read(source: bytes, root) -> ParsedFile:  # noqa: ANN001
    out = ParsedFile(language="solidity", parsed=True, has_errors=bool(root.has_error))
    left = [MAX_NODES]

    def doc_of(n) -> str:  # noqa: ANN001
        lines, at = [], n.prev_named_sibling
        while at is not None and at.type == "comment" and len(lines) < 40:
            raw = _say(at)
            if not raw.startswith(("///", "/**")):
                break
            lines.insert(0, raw)
            at = at.prev_named_sibling
        text = re.sub(r"^\s*(?:/\*\*|\*/|\*|///)\s?|\*/", "", "\n".join(lines), flags=re.M)
        return re.sub(r"@(?:dev|notice|title)\s*", "", text).strip()[:4000]

    def symbol(n, name: str, kind: str, parent: int | None, body=None, **more: object) -> int:  # noqa: ANN001
        head = _say(n)[: (body.start_byte - n.start_byte) if body is not None else 300]
        out.symbols.append(Symbol(name, kind, _line(n), n.end_point[0] + 1, signature=re.sub(r"\s+", " ", head).strip().rstrip("{").strip()[:300], doc=doc_of(n), parent=parent, exported=True, name_line=next((_line(c) for c in n.named_children if c.type == "identifier"), _line(n)), **more))
        return len(out.symbols) - 1

    def uses(n, owner: int | None) -> None:  # noqa: ANN001
        """Calls, events and types below a node."""
        stack = [n]
        while stack and left[0] > 0:
            left[0] -= 1
            c = stack.pop()
            if c.type == "emit_statement" or c.type == "revert_statement":
                what = next((x for x in c.named_children if x.type == "expression"), None)
                if what is not None and re.fullmatch(r"[\w.]+", _say(what)):
                    head, _, name = _say(what).rpartition(".")
                    out.calls.append(CallRef(name, _line(c), head, owner, "call", argc=-1, via="." if head else ""))
                stack.extend(reversed([x for x in c.named_children if x is not what]))
                continue
            if c.type == "expression" and _say(c)[-1:] == ")" and (m := _CALL.match(_say(c)[:600])) and c.named_child_count and not (c.named_children[0].type == "expression" and _say(c.named_children[0])[-1:] == ")" and False):
                recv, name = re.sub(r"\s", "", m[1]).rstrip("."), m[2]
                whole = _say(c)
                if name not in _OWN and not _PRIMITIVE.match(name) and _spans(whole, m.end() - 1):
                    count = sum(x.type == "call_argument" for x in c.named_children)
                    names = [_say(x) if re.fullmatch(r"[\w$]+", _say(x)[:80]) else "" for x in c.named_children if x.type == "call_argument"][:8]
                    out.calls.append(CallRef(name, _line(c), recv, owner, "call", argc=count, via="." if recv else "", args=names if any(names) else ()))
            elif c.type == "user_defined_type" and (name := _say(c).rsplit(".", 1)[-1]):
                out.calls.append(CallRef(name, _line(c), _say(c).rpartition(".")[0], owner, "type"))
            stack.extend(reversed(c.named_children))

    def member(n, holder: int | None) -> None:  # noqa: ANN001
        if n.type in ("function_definition", "constructor_definition", "modifier_definition", "fallback_receive_definition"):
            body = next((c for c in n.named_children if c.type == "function_body"), None)
            name = _named(n) or ("constructor" if n.type == "constructor_definition" else "receive" if _say(n).lstrip().startswith("receive") else "fallback")
            given = [c for c in n.named_children if c.type == "parameter"]
            types = {}
            for p in given:
                kind, var = _say(p.named_children[0]) if p.named_children else "", _named(p)
                if var and re.fullmatch(r"[A-Z]\w*", kind.rsplit(".", 1)[-1]):
                    types[var] = kind.rsplit(".", 1)[-1]
            for m in re.finditer(r"\b([A-Z]\w*)\s+(?:memory\s+|storage\s+|calldata\s+)?(\w+)\s*=", _say(body)[:60_000] if body is not None else ""):
                types.setdefault(m[2], m[1])
            kind = "constructor" if n.type == "constructor_definition" else "method" if holder is not None else "function"
            meta = {"types": types, "sure": sorted(types)} if types else {}
            if n.type == "modifier_definition":
                meta["modifier"] = True
            i = symbol(n, name, kind, holder, body, params=[_named(p) or _say(p)[:60] for p in given], meta=meta)
            for c in n.named_children:
                if c.type == "modifier_invocation" and (used := _say(c).split("(")[0].strip()):
                    out.calls.append(CallRef(used.rsplit(".", 1)[-1], _line(c), used.rpartition(".")[0], i, "call", argc=sum(x.type == "call_argument" for x in c.named_children)))
                elif c.type not in ("function_body",):
                    uses(c, i)
            if body is not None:
                uses(body, i)
        elif n.type in _SMALL:
            i = symbol(n, _named(n), _SMALL[n.type], holder)
            uses(n, i)
        elif n.type == "state_variable_declaration":
            kind, name = _say(n.named_children[0]) if n.named_children else "", _named(n)
            if holder is not None and name:
                out.symbols[holder].meta.setdefault("attrs", []).append({"name": name, "type": kind[:120], "line": _line(n)})
                if re.fullmatch(r"(?:\w+\.)*[A-Z]\w*", kind):
                    out.symbols[holder].meta.setdefault("types", {})[name] = kind.rsplit(".", 1)[-1]
            uses(n, holder)
        elif n.type == "using_directive":  # using SafeERC20 for IERC20
            uses(n, holder)

    for n in root.named_children:
        if n.type == "import_directive":
            path = next((_say(c).strip("\"'") for c in n.named_children if c.type == "string"), "")
            raw = _say(n)
            aliases = {}
            if box := re.search(r"\{([^}]*)\}", raw):
                for part in box[1].split(","):
                    if m := re.match(r"\s*(\w+)(?:\s+as\s+(\w+))?\s*$", part):
                        aliases[m[2] or m[1]] = m[1]
            elif m := re.search(r"\*\s+as\s+(\w+)|[\"']\s+as\s+(\w+)", raw):
                aliases[m[1] or m[2]] = "*"
            if path:
                out.imports.append(ImportRef(path, list(aliases.values()) or ["*"], aliases, _line(n)))
        elif n.type in _TYPES:
            body = next((c for c in n.named_children if c.type == "contract_body"), None)
            bases = [_say(c).split("(")[0].strip().rsplit(".", 1)[-1] for c in n.named_children if c.type == "inheritance_specifier"]
            i = symbol(n, _named(n), _TYPES[n.type], None, body, bases=bases)
            if n.type == "library_declaration":
                out.symbols[i].meta["library"] = True
            for c in body.named_children if body is not None else ():
                member(c, i)
        else:
            member(n, None)
    first = next((c for c in root.named_children if c.type == "comment" and "SPDX" not in _say(c)), None)
    out.doc = "" if first is None or out.symbols and doc_of_first(first, out) else re.sub(r"^\s*(?:/\*+|\*/|\*|//+)\s?|\*/", "", _say(first), flags=re.M).strip()[:2000]
    return out


def doc_of_first(comment, out: ParsedFile) -> bool:  # noqa: ANN001
    """Whether the first comment already describes the first definition."""
    return any(0 <= s.start_line - (comment.end_point[0] + 1) <= 1 for s in out.symbols[:1])


def _spans(whole: str, at: int) -> bool:
    """Whether the bracket at ``at`` closes at the very end, so that this call is the whole expression."""
    depth = 0
    for i in range(at, min(len(whole), 20_000)):
        depth += {"(": 1, ")": -1}.get(whole[i], 0)
        if not depth:
            return i == len(whole) - 1
    return True

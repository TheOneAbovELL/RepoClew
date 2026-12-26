"""Everything that analysis between functions needs to know about one function, as plain data.

``function_facts`` turns the syntax tree of a function into a small graph. Its nodes are the places where a
value rests: parameters, definitions, arguments, results of calls, returned values, conditions. An edge says
that the value of one reaches the other, how, and whether the syntax settles it. Calls, raised errors, checks
at the start and the conditions under which each of them runs are listed next to it.

A value can sit in a *part* of a variable: a field, a literal key, or ``#0`` for the first element. Parts are
one level deep, which keeps ``order.total`` and ``order.owner`` apart.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict
from collections.abc import Iterable

from tree_sitter import Node

from .explain import AUG, CATCH, COMMENT, FINALLY, NEW, first_line, fld, last_line
from .flow import (
    ARGUMENTS,
    ASSIGNS,
    AWAIT,
    CALLS,
    COMPREHENSION,
    FLAT,
    FUNCTIONS,
    IDENT,
    IF,
    INDEXED,
    JS,
    LISTS,
    LOOPS,
    MACROS,
    MEMBER,
    OWN_FIELD,
    RETURNS,
    SUPPORTED,
    SWITCHES,
    TYPES,
    VALUES,
    Builder,
    Event,
    Function,
    TooLarge,
    Variables,
    _assign,
    _reachable,
    _reaching,
    _refuse,
    clauses,
    find_function,
    key_text,
    locator,
    squash,
)
from .flow_effects import ASSERTS, effect_of
from .library import Names, field_kind
from .parsing import parse_tree, text

MAX_FACTS = 4000  # nodes of one function
SECONDS = 2.0  # for the reaching definitions of one function
IMPLICIT = {"java", "csharp", "kotlin", "cpp", "scala"}  # a bare name can be a field of the object
LOOSE = JS | {"python", "ruby", "php"}  # "and" and "or" give back one of their operands
ROOTS = {"module", "program", "source_file", "translation_unit", "compilation_unit"}
COMPARE = {"==", "===", "!=", "!==", "<", ">", "<=", ">=", "in", "not in", "is", "is not", "instanceof", "=~", "!~", "<=>", "eql?"}
BINARY = {"binary_operator", "binary_expression", "comparison_operator", "binary", "infix_expression", "comparison_expression", "equality_expression", "additive_expression", "multiplicative_expression", "range_expression"}
BOOLEAN = {"boolean_operator", "conjunction_expression", "disjunction_expression"}
NEGATED = {"not_operator"}
TERNARY = {"conditional_expression", "ternary_expression", "conditional"}
TEXTS = {"interpolation", "template_substitution", "template_string", "string", "interpolated_string_expression", "encapsed_string", "string_literal", "line_string_literal", "interpolated_expression", "concatenated_string", "heredoc_body", "f_string"}
KEYED = {"pair", "keyed_element", "field_initializer", "array_element_initializer", "shorthand_field_initializer"}
PLAIN = {"parenthesized_expression", "as_expression", "satisfies_expression", "non_null_expression", "type_cast_expression", "cast_expression", "try_expression", "reference_expression", "unary_expression", "prefix_expression", "spread_element", "list_splat", "dictionary_splat",
         "keyword_argument", "argument", "value_argument", "named_argument", "splat_argument", "hash_splat_argument", "expression_list", "variable_list", "literal_element", "jsx_expression", "object", "dictionary", "hash", "composite_literal", "literal_value", "initializer_list", "initializer_expression",
         "array_creation_expression", "struct_expression", "field_initializer_list", "set", "array_initializer", "array_expression", "slice_literal", "implicit_array_creation_expression", "anonymous_object_creation_expression", "conditional_access_expression", "sequence_expression",
         "checked_expression", "unsafe_block", "call_suffix", "postfix_unary_expression", "pointer_expression", "yield", "collection_literal", "interpolated_string_text", *AWAIT, *LISTS, *TERNARY}
ELEMENTS = {"jsx_element", "jsx_self_closing_element", "jsx_opening_element", "jsx_fragment"}


def callee_of(call: Node) -> tuple[Node | None, Node | None, str, str]:
    """(node of the called name, the object it is called on, its simple name, the callee as written)."""
    if call.type in ELEMENTS:
        head = fld(call, "open_tag") or call
        named = fld(head, "name")
        return named, None, text(named).split(".")[-1], text(named)
    callee = fld(call, "function", "method", "name", "constructor", "type", "macro") or (call.named_children[0] if call.named_children else None)
    if callee is None:
        return None, None, "", ""
    recv = fld(call, "object", "receiver", "scope")
    if recv is None and callee.type in MEMBER | {"scoped_identifier", "qualified_identifier", "member_binding_expression"}:
        recv = fld(callee, "object", "value", "operand", "expression", "argument", "path", "scope", "table") or (callee.named_children[0] if callee.named_child_count > 1 else None)
        whole = text(callee)
    elif recv is not None:
        whole = f"{text(recv)}{'->' if call.type.startswith(('member_call', 'nullsafe')) else '::' if call.type.startswith('scoped_call') else '.'}{text(callee)}"
    else:
        whole = text(callee)
    whole = re.sub(r"\s+", "", whole).replace("?.", ".")
    name = re.split(r"\.|::|->|\\|:", re.sub(r"<.*>|\(.*\)", "", text(callee), flags=re.S))[-1].strip()
    return callee, recv, name, whole[-300:]


def _arguments(call: Node) -> list[Node]:
    if call.type in ELEMENTS:
        return [c for c in (fld(call, "open_tag") or call).named_children if c.type == "jsx_attribute"]
    args = fld(call, "arguments") or next((c for c in call.named_children if c.type in ARGUMENTS), None)
    if args is None and (suffix := next((c for c in call.named_children if c.type == "call_suffix"), None)) is not None:
        args = next((c for c in suffix.named_children if c.type in ARGUMENTS), None)
    return [a for a in args.named_children if a.type not in COMMENT] if args is not None and args.type != "token_tree" else []


def _keyword(a: Node) -> str:
    if a.type in ("keyword_argument", "named_argument", "pair", "argument"):
        n = fld(a, "name", "key")
        return text(n).strip(":\"'") if n is not None else ""
    if a.type == "value_argument" and any(c.type == "=" for c in a.children):
        return text(a.named_children[0])
    if a.type == "jsx_attribute" and a.named_children:
        return text(a.named_children[0])
    return ""


def negate(cond: str) -> str:
    """The opposite of a condition in the notation of the source, without rewriting anything that is not obvious."""
    cond = cond.strip()
    for a, b in ((" is not None", " is None"), (" is None", " is not None"), (" != nil", " == nil"), (" == nil", " != nil"), (" !== null", " === null"), (" === null", " !== null"), (" != null", " == null"), (" == null", " != null")):
        if cond.endswith(a) and not re.search(r"\b(and|or)\b|&&|\|\|", cond):
            return cond[: -len(a)] + b
    if m := re.fullmatch(r"(?:not |!)([\w.$@]+(?:\([^()]*\))?)", cond):
        return m[1]
    if re.fullmatch(r"[\w.$@]+(\([^()]*\))?", cond):
        return f"not {cond}"
    return f"not ({cond})"


class Facts:
    def __init__(self, language: str, source: bytes, fn: Function, shallow: bool = False):
        self.lang, self.src, self.fn, self.shallow = language, source, fn, shallow
        self.lines = source.decode("utf-8", "replace").splitlines()
        self.nodes: list[dict] = []
        self.edges: list[list] = []  # [from, to, how, sure, change, part written, whether the part is lost]
        self.same: list[list] = []  # [definition, use, sure]
        self.calls: list[dict] = []
        self.notes: list[str] = []
        self.args: dict[tuple[int, int], int] = {}
        self.results: dict[tuple[int, int], int] = {}
        self.receivers: dict[tuple[int, int], int] = {}
        self.callees: set[tuple[int, int]] = set()
        self.quiet: set[int] = set()  # objects of calls such as session.add(x), which keep x elsewhere and not in themselves
        self.places: dict[tuple, int] = {}
        self.receives: dict[tuple[int, int], list[Event]] = defaultdict(list)
        self.ids: dict[int, int] = {}
        self.when: dict[int, list[dict]] = {}
        self.names = _names(language, source, _root(fn.node))

    # -- nodes -----------------------------------------------------------------
    def node(self, k: str, name: str, line: int, said: str = "", **more) -> int:  # noqa: ANN003
        if len(self.nodes) >= MAX_FACTS:
            raise TooLarge
        self.nodes.append({"k": k, "n": name, "l": line, "t": said or self.say(line)} | {a: b for a, b in more.items() if b is not None and b is not False and b != ""})
        return len(self.nodes) - 1

    def say(self, line: int) -> str:
        return squash(self.lines[line - 1], 160) if 0 < line <= len(self.lines) else ""

    def place(self, k: str, n: Node, said: str = "") -> int:
        key = (k, n.start_byte, n.end_byte)
        if key not in self.places:
            self.places[key] = self.node(k, "", first_line(n), said or squash(text(n), 120))
        return self.places[key]

    # -- building ----------------------------------------------------------------
    def run(self) -> dict | None:
        self.b = b = Builder(self.lang, self.src, self.fn)
        self.v = v = Variables(self.lang, self.fn)
        if self.shallow:
            _shallow(b, v, self.fn)
        else:
            b.run()
            v.collect()
        self.find = locator(b)
        self.live = _reachable(b)
        recv = fld(self.fn.node, "receiver")
        self.own = next((text(x) for x in _all(recv, {"identifier"})), "") if recv is not None and self.lang == "go" else ""
        self.walk_calls()
        v.events = [e for e in v.events if e.action != "change" or e.sure or e.node is None or e.node.start_byte not in self.quiet]
        for e in v.events:
            if e.action != "use" and e.value is not None:
                self.receives[(e.value.start_byte, e.value.end_byte)].append(e)
        self.events()
        for c in self.calls:
            for t in self.climb(c.pop("_node")):
                self.edges.append([c["result"], *t])
        conditions = self.conditions()
        certain: dict[int, bool] = {}
        for c in self.calls:
            step = c.pop("_step")
            c["if"] = [*conditions(step), *c["_inner"]]
            if step not in certain:
                certain[step] = step >= 0 and len(certain) < 300 and self.unavoidable(step)
            c["always"] = certain[step] and not c["nested"] and not c.pop("_partly")
            c.pop("_partly", None)
            c.pop("_inner")
        return self.report(conditions)

    def walk_calls(self) -> None:
        body = self.fn.node if not self.shallow else self.fn.body
        stack: list[tuple[Node, bool, bool]] = [(body, False, False)] if body is not None else []
        while stack:
            n, nested, later = stack.pop()
            t = n.type
            if n is not body and t in FUNCTIONS:
                if self.shallow:
                    continue
                nested = True
            if n is not body and t in TYPES and t != "module":
                continue
            component = t in ("jsx_element", "jsx_self_closing_element") and text(fld(fld(n, "open_tag") or n, "name"))[:1].isupper()
            if n.is_named and (t in CALLS or t in MACROS or component):
                self.call(n, nested, later)
            later = later or t in ("go_statement", "defer_statement")
            stack.extend((c, nested, later) for c in reversed(n.children))

    def call(self, n: Node, nested: bool, later: bool) -> None:
        callee, recv, name, whole = callee_of(n)
        if callee is None or not name:
            return
        line = callee.end_point[0] + 1
        i = len(self.calls)
        step = self.find(n.start_byte)
        lib = self.names.describe(n)
        args = []
        for at, a in enumerate(_arguments(n)[:40]):
            kw = _keyword(a)
            value = fld(a, "value") if kw else a
            if value is None:
                value = a.named_children[-1] if a.named_child_count else a
            spread = any(x in a.type for x in ("spread", "splat", "variadic"))
            idx = self.node("arg", kw, first_line(a), squash(text(value), 160), call=i, kw=kw)
            self.args[(a.start_byte, a.end_byte)] = idx
            args.append({"node": idx, "index": at, "kw": kw, "spread": spread, "constant": _constant(value)})
        if recv is not None:
            if effect_of(self.lang, whole, lib=lib) is not None and not (lib and any("this" in to for way in lib["steps"].values() for to in way)):
                self.quiet.add(recv.start_byte)
            idx = self.node("arg", "", first_line(recv), squash(text(recv), 160), call=i)
            self.receivers[(recv.start_byte, recv.end_byte)] = idx
            args.append({"node": idx, "index": -1, "kw": "", "spread": False, "constant": False})
        self.callees.add((callee.start_byte, callee.end_byte))
        result = self.node("call", name, line, squash(text(n), 160), call=i)
        self.results[(n.start_byte, n.end_byte)] = i
        p = n.parent
        while p is not None and p.type == "parenthesized_expression":
            p = p.parent
        self.calls.append({"name": name, "callee": whole, "line": line, "end": last_line(n), "result": result, "args": args, "new": n.type in NEW, "component": n.type in ELEMENTS, "nested": nested, "later": later, "lib": lib, "wait": p is not None and p.type in AWAIT,
                           "text": squash(text(n), 160), "caught": self.tries(n), "live": step in self.live or step < 0, "_step": step, "_node": n, **self.within_expression(n)})

    def within_expression(self, n: Node) -> dict:
        """Conditions inside a statement: ``a and f()``, ``f() if a else b``, ``a?.f()``."""
        found, partly, c, p = [], False, n, n.parent
        while p is not None and p != self.fn.node and p.type not in FLAT and p.type not in FUNCTIONS:
            t = p.type
            if t in TERNARY or t == "if_expression" and self.lang == "python":
                if self.lang == "python" and p.named_child_count == 3:
                    yes, cond, no = p.named_children
                else:
                    cond, yes, no = fld(p, "condition") or p.named_children[0], fld(p, "consequence", "body"), fld(p, "alternative")
                if c != cond and cond is not None and (c == yes or c == no):
                    said = squash(text(cond), 90)
                    found.append({"text": said if c == yes else negate(said), "line": first_line(cond), "kind": "if"})
                    partly = True
            elif t in BOOLEAN | BINARY and p.named_child_count >= 2 and c != p.named_children[0]:
                op = next((x.type for x in p.children if not x.is_named), "") or text(fld(p, "operator", "operators"))
                if op in ("and", "&&", "or", "||", "??", "?:"):
                    said = squash(text(p.named_children[0]), 90)
                    found.append({"text": said if op in ("and", "&&") else f"{said} is missing" if op in ("??", "?:") else negate(said), "line": first_line(p), "kind": "if"})
                    partly = True
            elif t in COMPREHENSION and not (c.type == "for_in_clause" and c == next((x for x in p.named_children if x.type == "for_in_clause"), None)):
                clause = next((x for x in p.named_children if x.type == "for_in_clause"), p)
                found.append({"text": squash(text(clause), 90), "line": first_line(clause), "kind": "loop"})
                partly = True
            elif t in CALLS and any(x.type == "optional_chain" for x in _all(fld(p, "function"), {"optional_chain"})):
                partly = True
            c, p = p, p.parent
        if any(x.type == "optional_chain" for x in _all(fld(n, "function"), {"optional_chain"})):
            partly = True
        return {"_inner": found[::-1], "_partly": partly}

    def events(self) -> None:
        """Nodes for definitions and uses, and the links between them."""
        keys: dict[str, list[Event]] = defaultdict(list)
        for e in self.v.events:
            n = e.node
            if n is None:
                continue
            own = self.field(e)
            slot = self.v.slots.get(e.name) if e.kind == "parameter" and not e.nested else None
            if e.action != "use":
                self.ids[id(e)] = self.node("param" if slot else "def", e.name, e.line, kind=e.kind, p=e.part if e.action == "define" else "", w=e.part if e.action == "change" else "", weak=e.action == "change", own=own, outside="#" not in e.key and not own and not self.shallow and not e.nested,
                                            unsure=not e.sure, slot=slot[0] if slot else None, nested=bool(e.nested), empty=e.value is None and e.kind != "parameter", constant=e.value is not None and _constant(e.value),
                                            sink=field_kind(self.names.member(n.parent), True) if e.action == "change" and e.part and n.parent is not None else "")
            else:
                if (n.start_byte, n.end_byte) in self.callees and (n.start_byte, n.end_byte) not in self.receivers:
                    continue
                if e.kind == "update" and not self.compound(n):
                    continue
                top, part, targets = self.use(e, n)
                self.ids[id(e)] = u = self.node("use", e.name, e.line, p=part, own=own or (part if e.name == self.own and self.own else ""), role=e.kind, nested=bool(e.nested), source=squash(text(top), 120), outer=self.outer(n))
                self.edges += [[u, *t] for t in targets]
            keys[e.key].append(e)
        stop = time.monotonic() + SECONDS
        for key, events in keys.items():
            if time.monotonic() > stop:
                self.notes.append("This function is long, so some of its variables were not followed.")
                break
            first: list[Event] = []
            if "#" not in key and any(e.action == "use" for e in events):
                e = Event(events[0].name, self.fn.node.start_byte, self.fn.node.start_byte, self.fn.start, "define", "outer", sure=False)
                first = [e]
                self.ids[id(e)] = self.node("outer", e.name, self.fn.start, own=self.field(e))
            for d, u in _reaching(self.b, _assign(self.b, events, self.find), first, fields=True):
                if id(d) in self.ids and id(u) in self.ids:
                    self.same.append([self.ids[id(d)], self.ids[id(u)], (d.sure or d.kind == "outer") and u.sure])

    def outer(self, n: Node) -> str:
        """Where a value comes from when a name is read, if a library says so: ``ctx.request.body``."""
        p = n.parent
        for _ in range(3):
            if p is None or p.type not in MEMBER:
                break
            if kind := field_kind(self.names.member(p), False):
                return kind
            p = p.parent
        return ""

    def field(self, e: Event) -> str:
        """The field of the object itself that a name stands for."""
        if OWN_FIELD.match(e.name) or e.name.startswith("@"):
            return re.sub(r"^(?:self|this|\$this)(?:\.|->|\?\.)#?|^@+", "", e.name)
        if self.own and e.name == self.own:
            return e.part
        if self.lang in IMPLICIT and "#" not in (e.key or e.name) and re.match(r"[a-z_]", e.name) and self.within_type():
            return e.name
        return ""

    def within_type(self) -> bool:
        p = self.fn.node.parent
        while p is not None:
            if p.type in TYPES:
                return True
            p = p.parent
        return self.lang == "cpp" and "::" in text(fld(self.fn.node, "declarator"))[:200]

    def compound(self, n: Node) -> bool:
        p = n.parent
        return p is not None and (p.type in AUG or p.type in ASSIGNS and fld(p, "left") == n and any(not c.is_named and re.fullmatch(r"[^\w\s=]+=", c.type) for c in p.children) or p.type in ("inc_statement", "dec_statement", "update_expression", "postfix_unary_expression"))

    def use(self, e: Event, n: Node) -> tuple[Node, str, list[list]]:
        """(the expression around a name that reads a part of it, that part, where the value goes)."""
        if e.kind == "update":
            at = [d for d in self.v.events if d.action != "use" and d.node is not None and d.node.start_byte == n.start_byte and id(d) in self.ids or d.node == n and d.action != "use"]
            return n, "", [["def", d, "transformed", True, squash(text(n.parent), 60), "", True] for d in at[:1]]
        c, part = n, ""
        p = c.parent
        if p is not None and p.type in MEMBER | INDEXED and p.named_children and self.same_place(p.named_children[0], c) and not self.is_callee(p) and (p.start_byte, p.end_byte) not in self.args:
            key = p.named_children[-1]
            while key.type in ("navigation_suffix", "indexing_suffix", "value_arguments", "value_argument", "bracketed_argument_list", "argument") and key.named_child_count == 1:
                key = key.named_children[0]
            if key.type == "literal_element" or p.type in MEMBER or "identifier" not in key.type and key.type != "variable_name":
                part = key_text(key)
            if part:
                c = p
        elif p is not None and p.type in MEMBER | INDEXED and self.same_place(p.named_children[0], c) and not self.is_callee(p):
            part = key_text(p.named_children[-1])  # f(order.total): the argument is the field
            c = p if part else c
        return c, part, self.climb(c)

    @staticmethod
    def same_place(a: Node, b: Node) -> bool:
        return (a.start_byte, a.end_byte) == (b.start_byte, b.end_byte)

    def is_callee(self, n: Node) -> bool:
        return (n.start_byte, n.end_byte) in self.callees

    # -- where the value of an expression goes ----------------------------------------
    def climb(self, c: Node) -> list[list]:
        """[target, how, sure, change, part written, whether the part of the value is lost] for each place that receives it."""
        out: list[list] = []
        how, sure, change, part, lost = "assigned", True, "", "", False
        origin = (c.start_byte, c.end_byte)  # the result of a call may leave the call it belongs to
        if c.type == "shorthand_property_identifier":
            how, part = "stored", text(c)
        for _ in range(60):
            at = (c.start_byte, c.end_byte)
            if at in self.args:
                i = self.args[at]
                out.append([i, how, sure, change, part, lost])
                box = c.parent
                for d in self.receives.get((box.start_byte, box.end_byte), []) if box is not None else []:
                    out.append(["def", d, "stored", False, f"added with {self.calls[self.nodes[i]['call']]['name']}()", "", True])
                return out
            if at in self.receivers and self.is_receiver(c):
                return [*out, [self.receivers[at], how, sure, change, part, lost]]
            if at in self.receives:
                out += [["def", d, how, sure and d.sure, change, part, lost] for d in self.receives[at]]
                p = c.parent
                if p is None or p.type not in ("assignment_expression", "named_expression", "assignment"):
                    return out
                if p.parent is None or p.parent.type.endswith("_statement") or p.parent.type in FLAT:
                    return out
                c = p
                continue
            p = c.parent
            if p is None or p == self.fn.node or p.type in FUNCTIONS:
                if p == self.fn.node and c == self.fn.body and c.type not in FLAT | {"body_statement"}:
                    out.append([self.place("ret", c), how, sure, change, part, lost])
                return out
            t = p.type
            if t in RETURNS or t in ("yield_statement", "yield", "yield_expression", "arrow_expression_clause") or t == "jump_expression" and text(p).startswith("return"):
                return [*out, [self.place("ret", p), how, sure, change or ("one at a time" if "yield" in t else ""), part, lost]] if not self.nested(p) else out
            if t == "argument_list" and p.parent is not None and p.parent.type in RETURNS:
                c = p
                continue
            if t in FLAT or t in ("body_statement", "case_clause", "match_block"):
                last = p.named_child_count and p.named_children[-1] == c
                if last and self.lang in VALUES and p == self.fn.body and not c.type.endswith("_statement"):
                    return [*out, [self.place("ret", c), how, sure, change, part, lost]]
                if last and self.lang in VALUES | {"kotlin"} and p.parent is not None and p.parent.type in IF | SWITCHES | {"match_arm", "when_entry", "then", "else"} and p.parent.parent is not None:
                    c, sure = p, False
                    continue
                return out
            if t == "function_body" and self.lang == "kotlin" and text(p).startswith("="):
                return [*out, [self.place("ret", c), how, sure, change, part, lost]]
            if self.decides(p, c):
                return [*out, [self.place("cond", c), how, sure, change, part, lost]]
            if t in BINARY | BOOLEAN:
                op = next((x.type for x in p.children if not x.is_named), "") or text(fld(p, "operator", "operators"))
                if op in COMPARE or t == "comparison_operator":
                    return [*out, [self.place("cond", p), how, sure, change, part, lost]]
                if op in ("and", "or", "&&", "||", "??", "?:"):
                    if self.lang not in LOOSE and op in ("&&", "||"):
                        return [*out, [self.place("cond", p), how, sure, change, part, lost]]
                    c = p
                    continue
                how, change, part, lost, c = "transformed", change or squash(text(p), 60), "", True, p
                continue
            if t in NEGATED or t in ("unary_expression", "prefix_expression", "unary", "prefix_unary_expression", "unary_op_expression") and text(p).startswith(("!", "not ")) and not text(p).startswith("!="):
                return [*out, [self.place("cond", p), how, sure, change, part, lost]]
            if t in TEXTS:
                how, change, part, lost, c = "transformed", change or "put into text", "", True, p
                continue
            if t in COMPREHENSION or t == "for_in_clause":
                if t == "for_in_clause" and fld(p, "right") != c:
                    return out
                if t == "for_in_clause":
                    how, change, part, lost = "transformed", change or "each element", "", True
                c = p
                continue
            if t in MEMBER:
                if not self.same_place(p.named_children[0], c):
                    return out
                if self.is_callee(p):
                    return out
                key = key_text(p.named_children[-1]) or "a field"
                how, change, part, lost, c = "transformed", change or f"its {key}", "", True, p
                continue
            if t in INDEXED:
                if t == "pointer_expression":
                    c = p
                    continue
                if not self.same_place(p.named_children[0], c):
                    return [*out, [self.place("cond", p), how, sure, change or "used to look something up", part, lost]]
                how, change, part, lost, c = "transformed", change or "one element of it", "", True, p
                continue
            if t in KEYED:
                key = fld(p, "key", "field", "name") or p.named_children[0]
                if key == c and p.named_child_count > 1:
                    return out
                part = part or key_text(key)
                how, c = "stored", p
                continue
            if t in ("jsx_attribute", "jsx_element", "jsx_self_closing_element", "jsx_fragment", "jsx_opening_element"):
                if at in self.results:
                    return out
                return [*out, [self.place("page", p if t == "jsx_attribute" else c), how, sure, change or (f"attribute {text(p.named_children[0])}" if t == "jsx_attribute" else ""), part, lost]]
            if t in LISTS:
                if p.named_child_count > 1 or t not in ("expression_list", "pattern_list"):
                    how, part = "stored" if t not in ("expression_list", "pattern_list") else how, part or f"#{[x for x in p.named_children if x.type not in COMMENT].index(c)}"
                c = p
                continue
            if t in ASSIGNS and p.parent is not None and p.parent.type == "initializer_expression" and fld(p, "right") == c:
                how, part, c = "stored", part or key_text(fld(p, "left")), p
                continue
            if c.type == "initializer_expression" and (made := self.results.get((p.start_byte, p.end_byte))) is not None:
                return [*out, [self.calls[made]["result"], how, sure, change, part, lost]]
            if at in self.results and at != origin or t in CALLS or t in ARGUMENTS and not self.is_group(p):
                return out
            if t.endswith(("_statement", "_declaration")) or t in ASSIGNS or t in LOOPS or t in TYPES or t in ("with_item", "decorator", "ERROR", "match_guard", "type_annotation") or t in ROOTS:
                return out
            if t not in PLAIN and t not in IF | SWITCHES:
                sure = False
            if t in ("object", "dictionary", "hash", "composite_literal", "struct_expression", "set"):
                how = "stored"
            c = p
        return out

    def is_receiver(self, c: Node) -> bool:
        p = c.parent
        return p is not None and (self.is_callee(p) or p.type in CALLS)

    @staticmethod
    def is_group(p: Node) -> bool:
        return p.type == "token_tree"

    def nested(self, n: Node) -> bool:
        p = n.parent
        while p is not None and p != self.fn.node:
            if p.type in FUNCTIONS:
                return True
            p = p.parent
        return False

    def decides(self, p: Node, c: Node) -> bool:
        t = p.type
        if p.child_by_field_name("condition") == c:
            return True
        if t == "conditional_expression" and self.lang == "python":
            return p.named_child_count == 3 and p.named_children[1] == c
        if t in ("when_subject", "case_guard", "if_clause", "guard", "match_guard", "assert_statement"):
            return True
        if t in IF | {"while_statement"} and c.type not in FLAT and fld(p, "consequence", "body", "alternative") != c and p.named_children and p.named_children[0] == c:
            return True
        return t in SWITCHES and (fld(p, "value", "subject") == c or self.lang == "csharp" and p.named_children[0] == c)

    # -- conditions -----------------------------------------------------------------------
    def conditions(self):  # noqa: ANN201
        """A function from a step to the outcomes that must all have happened before the step can run."""
        b, live = self.b, self.live
        nxt: dict[int, list[tuple[int, str]]] = defaultdict(list)
        for (a, c, kind) in b.edges:
            nxt[a].append((c, kind))
        self.nxt = nxt
        deciders = [i for i in live if i >= 0 and b.steps[i].kind in ("branch", "loop", "handler")]
        found: dict[int, list[dict]] = defaultdict(list)
        if len(deciders) * len(b.edges) > 600_000:
            self.notes.append("This function is long, so the conditions inside it are not worked out.")
            return lambda i: []

        def reach(starts: Iterable[int], without: int) -> set[int]:
            seen, stack = set(), [s for s in starts if s != without]
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                stack.extend(c for c, _ in nxt[x] if c != without and c not in seen)
            return seen

        for d in sorted(deciders):
            free = reach([0], d) if d else set()
            under = live - free - {d}
            if not under:
                continue
            s = b.steps[d]
            if s.kind == "handler":
                for i in under:
                    found[i].append({"text": s.label, "line": s.start, "kind": "exception"})
                continue
            sides = [(c, kind, reach([c], d)) for c, kind in dict.fromkeys(nxt[d]) if kind != "exception"]
            for i in under:
                ways = [(c, kind) for c, kind, seen in sides if i in seen]
                if len(ways) != 1 or ways[0][1] in ("done", "repeat", "next", "return"):
                    continue
                c, kind = ways[0]
                label = s.label
                if s.kind == "loop":
                    found[i].append({"text": label, "line": s.start, "kind": "loop"})
                    continue
                m = re.match(r"(if|unless|elif|while)\s+", label)
                cond = label[m.end():] if m else label
                if m is None and c >= 0 and re.match(r"(case|when|default|else|_)\b", b.steps[c].label) or m is None and re.match(r"(switch|match|case|when)\b", label):
                    found[i].append({"text": f"{label}: {b.steps[c].label}" if c >= 0 else f"none of the cases of {label}", "line": b.steps[c].start if c >= 0 else s.start, "kind": "case"})
                    continue
                yes = (kind == "true") != bool(m and m[1] == "unless")
                found[i].append({"text": cond if yes else negate(cond), "line": s.start, "kind": "if"})
        return lambda i: found.get(i, [])

    @staticmethod
    def named(types: set[str]) -> list[str]:
        """The types of a handler without the variable that receives the error: ``catch (IOException ex)``."""
        return sorted(t for t in types if t[:1].isupper()) or sorted(types)

    def tries(self, n: Node) -> list[dict]:
        """The handlers around a place inside this function, innermost first."""
        out, c, p = [], n, n.parent
        while p is not None and c != self.fn.node:
            if p.type in FUNCTIONS and p != self.fn.node:
                return out
            if c.type not in CATCH | FINALLY | {"else_clause", "else"}:
                for h in clauses(p):
                    types, everything = self.b.caught(h)
                    out.append({"types": self.named(types)[:8], "all": everything, "line": first_line(h)})
            c, p = p, p.parent
        return out

    # -- results -----------------------------------------------------------------------------
    def linear(self, i: int, kind: str) -> int:
        """The raise or return that one side of a branch runs into without another decision, or -1."""
        ways = [c for c, k in self.nxt[i] if k == kind]
        for _ in range(4):
            if len(ways) != 1 or ways[0] < 0:
                return -1
            s = self.b.steps[ways[0]]
            if s.kind in ("raise", "return"):
                return ways[0]
            if s.kind != "step":
                return -1
            ways = [c for c, k in self.nxt[ways[0]] if k == "next"]
        return -1

    def report(self, conditions) -> dict:  # noqa: ANN001
        b, live = self.b, self.live
        raises, returns, requires, ensures = [], [], [], []
        for i in sorted(x for x in live if x >= 0):
            s = b.steps[i]
            if s.kind == "raise":
                caught = self.tries(s.node) if s.node is not None else []
                kind, again = s.thrown, False
                if not kind and s.node is not None and (h := self.handler(s.node)) is not None:
                    types, _ = b.caught(h)
                    kind, again = " or ".join(self.named(types)[:3]), True
                raises.append({"type": kind, "line": s.start, "text": s.label, "if": conditions(i), "caught": caught, "again": again, "panic": self.lang in ("go", "rust")})
            elif s.kind == "return":
                raw = re.sub(r"^(return|yield return|co_return)\b\s*|;$", "", s.label).strip()
                returns.append({"line": s.start, "text": raw, "if": conditions(i)})
            elif s.kind == "branch":
                early = all(c["kind"] == "if" and c.get("guard") for c in conditions(i))
                for side in ("true", "false"):
                    to = self.linear(i, side)
                    if to < 0 or b.steps[to].kind != "raise" or not early:
                        continue
                    caught = self.tries(b.steps[to].node) if b.steps[to].node is not None else []
                    if any(h["all"] or b.steps[to].thrown in h["types"] for h in caught):
                        continue
                    m = re.match(r"(if|unless)\s+", s.label)
                    if m is None:
                        continue
                    cond = s.label[m.end():]
                    must = negate(cond) if (side == "true") == (m[1] == "if") else cond
                    what = b.steps[to].thrown
                    requires.append({"text": f"{must}, otherwise it {'panics' if self.lang in ('go', 'rust') else f'raises {what}' if what else 'raises an error'}", "line": s.start})
                    for x in live:  # what follows a guard is not made conditional by it when looking for further guards
                        for c in conditions(x) if x >= 0 else []:
                            if c["line"] == s.start and c["kind"] == "if":
                                c["guard"] = True
            elif s.kind == "step" and s.node is not None:
                bare = s.node.named_children[0] if s.node.type == "expression_statement" and s.node.named_child_count == 1 else s.node
                if bare.type == "assert_statement" and bare.named_children and not conditions(i):
                    requires.append({"text": f"{squash(text(bare.named_children[0]), 100)}, otherwise the assertion fails", "line": s.start})
                elif bare.type in CALLS | MACROS and not conditions(i):
                    _, _, _, whole = callee_of(bare)
                    if ASSERTS.match(whole) and (args := _arguments(bare)):
                        requires.append({"text": f"{squash(text(args[0]), 100)}, checked by {whole}", "line": s.start})
        always = self.always()
        for r in returns[:12]:
            only = [c["text"] for c in r["if"] if c["kind"] != "loop"]
            ensures.append({"text": (f"Returns {r['text']}" if r["text"] else "Returns nothing") + (f" when {' and '.join(only[-2:])}" if only else ""), "line": r["line"], "kind": "return"})
        ensures += always
        params = []
        for name, (slot, part) in self.v.slots.items():
            params.append({"name": name, "slot": slot, "part": part, **self.declared(name)})
        about = {"name": self.fn.name, "start": self.fn.start, "end": self.fn.end}
        ids = self.ids
        edges = [[a, ids[id(e[1])], *e[2:]] if e[0] == "def" else [a, *e] for a, *e in self.edges if e[0] != "def" or id(e[1]) in ids]
        for r in raises + self.calls:
            for c in r["if"]:
                c.pop("guard", None)
        yields = any(x.type in ("yield", "yield_expression", "yield_statement") and not self.nested(x) for x in _all(self.fn.body, {"yield", "yield_expression", "yield_statement"})) if self.fn.body is not None else False
        head = self.src[self.fn.node.start_byte:self.fn.body.start_byte if self.fn.body is not None else self.fn.node.end_byte].decode("utf-8", "replace")
        return {"function": about, "module": self.shallow, "nodes": self.nodes, "edges": edges, "same": self.same, "calls": self.calls, "params": params, "raises": raises, "returns": returns, "requires": requires, "ensures": ensures,
                "changes": self.changes(), "async": bool(re.search(r"\b(async|suspend)\b", head)), "yields": yields, "errors": self.fn.node.has_error and not self.shallow, "notes": self.notes}

    def handler(self, n: Node) -> Node | None:
        p = n.parent
        while p is not None and p != self.fn.node:
            if p.type in CATCH:
                return p
            p = p.parent
        return None

    def unavoidable(self, step: int) -> bool:
        """Whether every normal way through the function passes this step."""
        if step == 0:
            return True
        seen, stack = {step}, [0]
        while stack:
            x = stack.pop()
            if x not in seen:
                seen.add(x)
                stack.extend(c for c, k in self.nxt[x] if k != "exception")
        return self.b.EXIT not in seen

    def always(self) -> list[dict]:
        """Fields that every normal way out has set."""
        out: list[dict] = []
        for e in self.v.events:
            own = self.field(e)
            if e.action == "use" or not own or e.nested or not e.sure or len(out) >= 12:
                continue
            step = self.find(e.at)
            if step < 0:
                continue
            if self.unavoidable(step):
                out.append({"text": f"{e.name}{'.' + e.part if e.part and e.name == self.own else ''} has been set", "line": e.line, "kind": "state"})
        return out

    def changes(self) -> list[dict]:
        """What stays changed after the function has returned: fields, arguments, variables outside."""
        out: dict[tuple, dict] = {}
        params = {e.key for e in self.v.events if e.kind == "parameter" and not e.nested}
        for e in self.v.events:
            if e.action == "use" or e.kind in ("parameter", "loop", "import"):
                continue
            if self.on_a_copy(e):
                continue
            own = self.field(e)
            if own:
                what, name = "field", e.name if e.name != self.own else f"{e.name}.{e.part}"
            elif e.action == "change" and e.key in params:
                what, name = "argument", f"{e.name}.{e.part}" if e.part and not e.part.startswith("#") else e.name
            elif "#" not in e.key and not self.shallow and (e.name in self.v.free or self.lang not in ("python", "ruby", "php") or e.action == "change"):
                what, name = "outside", e.name
            else:
                continue
            out.setdefault((what, name), {"name": name, "what": what, "field": own, "line": e.line, "sure": e.sure and not e.nested})
        return list(out.values())[:60]

    def on_a_copy(self, e: Event) -> bool:
        """``r.x = 1`` changes only a copy when r was passed by value (Go, C, C++), and ``Load(&x)`` changes nothing."""
        n = e.node
        if n is None or self.lang not in ("go", "c", "cpp"):
            return False
        p = n.parent
        if not e.sure:
            call = p.parent.parent if p is not None and p.type in ("unary_expression", "pointer_expression") and p.parent is not None else None
            return call is not None and call.type in CALLS and bool(re.match(r"(Load|Get|Is|Has|Print|Fprint|Sprint|Marshal|Encode|Equal|Compare|Len)", callee_of(call)[2]))
        if p is None or p.type not in ("selector_expression", "field_expression") or p.parent is None or p.parent.type in INDEXED | MEMBER or "->" in text(p):
            return False
        home = next((x for x in self.v.events if x.name == e.name and x.kind == "parameter" and x.key == e.key), None)
        d = home.node.parent if home is not None and home.node is not None else None
        while d is not None and "parameter" not in d.type:
            d = d.parent
        return d is not None and not re.search(r"[*&]", text(d)[:200])

    def declared(self, name: str) -> dict:
        """How a parameter is written: its text, and whether a call may leave it out."""
        e = next((x for x in self.v.events if x.name == name and x.kind == "parameter" and not x.nested), None)
        n = e.node if e is not None else None
        while n is not None and n.parent is not None and n.parent.type not in ("parameters", "formal_parameters", "parameter_list", "function_value_parameters", "method_parameters", "lambda_parameters", "block_parameters", "formal_parameter_list", "closure_parameters"):
            if n.parent == self.fn.node:
                break
            n = n.parent
        if n is None:
            return {"text": name, "optional": False}
        raw = squash(text(n), 120)
        optional = n.type in ("default_parameter", "typed_default_parameter", "assignment_pattern", "optional_parameter", "keyword_parameter") and (n.type != "keyword_parameter" or fld(n, "value") is not None) or fld(n, "value", "default_value") is not None
        optional = optional or any(x in n.type for x in ("splat", "rest", "variadic", "spread")) or raw.startswith(("*", "...")) or self.lang in ("csharp", "kotlin", "cpp") and "=" in raw
        if self.lang in JS and n.type not in ("required_parameter", "optional_parameter"):
            optional = True  # nothing makes a JavaScript caller pass it
        after = n.next_sibling
        if self.lang == "kotlin" and after is not None and after.type == "=":
            optional = True
        return {"text": raw, "optional": bool(optional)}


_latest: list[tuple[str, bytes, Names]] = []  # the file that was looked at last: its functions are asked for one after another


def _root(n: Node) -> Node:
    while n.parent is not None:
        n = n.parent
    return n


def _names(language: str, source: bytes, root: Node) -> Names:
    if not (_latest and _latest[0][0] == language and _latest[0][1] is source and _latest[0][2].root == root):
        _latest[:] = [(language, source, Names(language, root, callee_of))]
    return _latest[0][2]


def _constant(n: Node) -> bool:
    """Whether an expression names no variable and calls nothing."""
    if n.end_byte - n.start_byte > 2000:
        return False
    return not _all(n, IDENT | CALLS | {"constant"}) and n.type not in IDENT and n.type != "constant" and not text(n).startswith(("self", "this", "$"))


def _all(n: Node | None, types: set[str]) -> list[Node]:
    out, stack = [], [n] if n is not None else []
    while stack and len(out) < 50:
        c = stack.pop()
        if c.type in types and c.is_named:
            out.append(c)
        stack.extend(reversed(c.children))
    return out


def _shallow(b: Builder, v: Variables, fn: Function) -> None:
    """Read the statements of a file that are outside every function and type."""
    entry = b.add("entry", "the file", (1, 1), [], [])
    top = [c for c in fn.node.named_children if c.type not in COMMENT]
    keep = [c for c in top if c.type not in FUNCTIONS | TYPES | {"decorated_definition"}]
    b.join(b.block(keep, [(entry, "next")]), b.EXIT)
    v.nested = None
    visit = v.function
    v.function = lambda n: None  # type: ignore[method-assign]
    try:
        for c in keep:
            v.visit(c)
    finally:
        v.function = visit  # type: ignore[method-assign]
    for e in v.events:
        e.key = v.resolve(e.name, e.at if e.action == "use" else max(e.at, e.when - 1), e.action != "use")


def function_facts(language: str, source: bytes, line: int, root: Node | None = None) -> dict:
    """The facts about the function around a line, or about the top level of the file when no function is there."""
    if language not in SUPPORTED:
        return {"reason": _refuse(language)}
    if root is None:
        tree = parse_tree(language, source)
        if tree is None:
            return {"reason": "This file is too large to analyse."}
        root = tree.root_node
    fn, shallow = find_function(root, language, line), False
    if fn is None:
        fn, shallow = Function(root, "", 1, last_line(root), root), True
    try:
        return Facts(language, source, fn, shallow).run() | {"reason": ""}
    except (TooLarge, RecursionError):
        return {"reason": "This function is too large or too deeply nested to analyse.", "function": {"name": fn.name, "start": fn.start, "end": fn.end}}


__all__ = ["callee_of", "function_facts", "negate"]

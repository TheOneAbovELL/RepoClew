"""Control flow and data flow inside one function, read from the syntax tree.

``control_flow`` builds a control-flow graph with one node per statement or
condition. ``data_flow`` runs reaching definitions over that graph. Nothing is
executed; whatever the syntax cannot settle is returned as inferred or noted.

Conventions of the graph:
- a ``switch`` or ``match`` is a branch. ``true`` leads to each case, ``false`` to the
  default, or past the statement when nothing matches;
- a ``finally`` block appears once, and every way out of the ``try`` passes through it;
- inside ``try``, each statement that makes a call can fail, so it has an exception edge.
  Outside ``try`` only explicit raises are drawn.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from tree_sitter import Node

from .explain import AUG, CALL, CATCH, COMMENT, ELIF, FINALLY, FUNC, LOOP, NEW, first_line, fld, last_line
from .languages import BY_ID
from .parsing import parse_source, parse_tree, text

SUPPORTED = ("python", "javascript", "jsx", "typescript", "tsx", "java", "go", "csharp", "c", "cpp", "php", "ruby", "rust", "kotlin", "scala", "lua")  # control flow and data flow
CONTROL_ONLY = ("swift", "dart")
JS = {"javascript", "jsx", "typescript", "tsx"}
MAX_NODES = 160
MERGE_ABOVE = 90
MAX_STATEMENTS = 6000

LAMBDA = {"arrow_function", "function_expression", "generator_function", "lambda", "closure_expression", "func_literal", "lambda_expression", "anonymous_function",
          "anonymous_function_creation_expression", "lambda_literal", "anonymous_method_expression", "async_block"}
FUNCTIONS = FUNC | LAMBDA | {"compact_constructor_declaration", "destructor_declaration", "operator_declaration", "conversion_operator_declaration", "accessor_declaration",
                             "getter", "setter", "secondary_constructor", "anonymous_initializer"}
TYPES = {"class_definition", "class_declaration", "class_specifier", "struct_specifier", "struct_item", "enum_item", "impl_item", "trait_item", "interface_declaration", "enum_declaration",
         "record_declaration", "struct_declaration", "class", "module", "object_declaration", "abstract_class_declaration"}
IF = {"if_statement", "if_expression", "if", "unless", "if_modifier", "unless_modifier"}
MODIFIER_LOOPS = {"while_modifier", "until_modifier"}
LOOPS = LOOP | MODIFIER_LOOPS | {"do_while_expression"}
BOTTOM_TESTED = {"do_statement", "do_while_statement", "do_while_expression", "repeat_statement", "repeat_while_statement"}
SWITCHES = {"switch_statement", "switch_expression", "expression_switch_statement", "type_switch_statement", "select_statement", "match_statement", "match_expression",
            "when_expression", "case", "case_match"}
VALUES = {"rust", "ruby", "scala"}  # the last expression of a body is what the function gives back
CASES = {"case_clause", "switch_case", "switch_default", "switch_block_statement_group", "switch_rule", "switch_section", "switch_expression_arm", "expression_case", "type_case",
         "default_case", "communication_case", "case_statement", "default_statement", "match_conditional_expression", "match_default_expression", "match_arm", "when_entry", "when", "in_clause", "switch_entry", "switch_statement_case", "switch_statement_default"}
TRIES = {"try_statement", "try_with_resources_statement"}
HANDLERS = CATCH
RETURNS = {"return_statement", "return_expression", "return", "co_return_statement"}
THROWS = {"raise_statement", "throw_statement", "throw_expression"}
BREAKS = {"break_statement", "break_expression", "break"}
CONTINUES = {"continue_statement", "continue_expression", "continue", "next"}
FLAT = {"block", "statement_block", "compound_statement", "statement_list", "statements", "then", "do", "colon_block", "control_structure_body", "block_body", "function_body",
        "else_clause", "else", "else_statement", "unsafe_block", "switch_body", "constructor_body", "declaration_list"}
SCOPED = {"with_statement", "using_statement", "synchronized_statement", "lock_statement", "fixed_statement", "checked_statement", "labeled_statement", "labelled_statement"}
PREPROCESSOR = {"preproc_if", "preproc_ifdef", "preproc_elif", "preproc_else", "preproc_elifdef"}
AWAIT = {"await", "await_expression", "co_await_expression"}
MACROS = {"macro_invocation"}
CALLS = (CALL - {"command"}) | NEW | {"implicit_object_creation_expression"}
FALLTHROUGH = JS | {"c", "cpp", "java", "php", "csharp"}
CATCH_ALL = {"Exception", "BaseException", "Throwable", "StandardError", "System.Exception", "\\Exception", "\\Throwable", "..."}
EMBEDDED = {"rust": {"if_expression", "match_expression", "loop_expression"}, "kotlin": {"if_expression", "when_expression", "try_expression"},
            "ruby": {"if", "unless", "case", "case_match", "begin"}, "java": {"switch_expression"}, "csharp": {"switch_expression"}, "php": {"match_expression"}, "scala": {"if_expression", "match_expression", "try_expression"}}
PANIC = re.compile(r"^(panic|todo|unimplemented|unreachable|bail)$")
QUIT = re.compile(r"^(?:sys\.exit|os\._exit|exit|quit|die|abort|_exit|std::exit|os\.Exit|log\.Fatal(?:f|ln)?|System\.exit|process\.exit|std::process::exit|process::exit|Environment\.Exit|exitProcess)$")
BLOCK_LOOPS = {"each", "each_with_index", "each_pair", "each_key", "each_value", "each_slice", "each_cons", "each_char", "each_line", "times", "upto", "downto", "step", "loop", "reverse_each"}
EDGE = {"return": "return", "raise": "exception", "maybe": "exception", "break": "next", "continue": "repeat", "goto": "next"}


def squash(s: str, limit: int = 100) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


# ---- finding the function ----------------------------------------------------------
@dataclass
class Function:
    node: Node
    name: str
    start: int
    end: int
    body: Node | None

    @property
    def unnamed(self) -> bool:
        return not self.name


def _function_name(n: Node, language: str) -> str:
    if n.type in ("function_definition",) and language in ("c", "cpp"):
        d = n.child_by_field_name("declarator")
        while d is not None and d.child_by_field_name("declarator") is not None:
            d = d.child_by_field_name("declarator")
        if d is not None and d.type.endswith("_declarator"):
            d = next(iter(d.named_children), d)
        return squash(text(d).split("(")[0], 80)
    named = n.child_by_field_name("name")
    if named is None and n.type not in LAMBDA:
        named = next((c for c in n.named_children if c.type in ("simple_identifier", "identifier", "name")), None)
    if named is not None:
        return text(named)
    if n.type in ("secondary_constructor", "anonymous_initializer"):
        return "constructor"
    if n.type == "accessor_declaration":
        return text(n).split("{")[0].strip() or "accessor"
    p = n.parent
    if p is not None and p.type in ("parenthesized_expression", "expression_list"):
        p = p.parent
    if p is not None and p.type in ("variable_declarator", "public_field_definition", "field_definition", "pair", "assignment_expression", "assignment", "short_var_declaration", "let_declaration", "keyword_argument"):
        named = fld(p, "name", "property", "key", "left", "pattern")
        return squash(text(named), 80)
    return ""


def _body(n: Node) -> Node | None:
    b = fld(n, "body", "block")
    if b is None:
        b = next((c for c in n.named_children if c.type in ("function_body", "block", "compound_statement", "statement_block", "statements", "constructor_body")), None)
    return b


def _dart_function(n: Node) -> Function | None:
    """In Dart the signature and the body are siblings."""
    head = n.prev_named_sibling
    if head is None or "signature" not in head.type:
        return None
    while (inner := next((c for c in head.named_children if c.type.endswith("_signature")), None)) is not None:
        head = inner
    named = fld(head, "name") or next((c for c in head.named_children if c.type == "identifier"), None)
    body = next((c for c in n.named_children if c.type not in COMMENT), None)
    return Function(n, text(named), first_line(n.prev_named_sibling), last_line(n), body)


ABOVE = {"decorator", "attribute_item", "attribute_list", "annotation", "marker_annotation"}
WRAPPERS = {"decorated_definition", "export_statement", "lexical_declaration", "variable_declaration", "variable_declarator"}


def _belongs_below(n: Node, language: str) -> bool:
    """Whether a node says something about the declaration after it: a decorator, an attribute or a documentation comment."""
    return n.type in ABOVE or n.type.endswith("comment") and (text(n).startswith(("/**", "///")) or language in ("go", "ruby", "lua"))


def _head_line(root: Node, language: str, line: int) -> int:
    """For a line of decorators, attributes or documentation above a function, the line where the function itself begins."""
    n: Node | None = root
    while n is not None:
        n = next((c for c in n.children if c.is_named and first_line(c) <= line <= last_line(c)), None)
        if n is None or not _belongs_below(n, language):
            continue
        end, below = last_line(n), n.next_named_sibling
        while below is not None and _belongs_below(below, language) and first_line(below) <= end + 1:
            end, below = last_line(below), below.next_named_sibling
        if below is None or first_line(below) > end + 1:
            return line
        while below.type in WRAPPERS and below.named_children:
            below = fld(below, "definition", "declaration", "value") or next((c for c in below.named_children if c.type in WRAPPERS | FUNCTIONS), below.named_children[-1])
        return first_line(fld(below, "name") or below) if below.type in FUNCTIONS or below.type == "method_signature" else line
    return line


def find_function(root: Node, language: str, line: int) -> Function | None:
    """The function around a line. A short unnamed callback counts as part of the function that contains it.

    Decorators, attributes and documentation above a function belong to it.
    """
    line = _head_line(root, language, line)
    found: list[Function] = []
    stack = [root]
    while stack:
        n = stack.pop()
        if not first_line(n) <= line <= last_line(n):
            continue
        t = n.type
        if language == "dart" and t in ("class_body", "program", "mixin_body", "extension_body"):
            found += [f for c in n.named_children if c.type == "function_body" and (f := _dart_function(c)) is not None and f.start <= line <= f.end]
        block = language == "ruby" and t in ("do_block", "block") and not found and n.parent is not None and n.parent.type in ("call", "method_call")
        if n.is_named and (t in FUNCTIONS or block):
            head = n.parent if n.parent is not None and n.parent.type == "decorated_definition" else n
            body = _body(n)
            if body is not None or t == "method":
                name = "" if block else _function_name(n, language)
                f = Function(n, name, first_line(head), last_line(n), body)
                inline = f.unnamed and (f.start == f.end or line in (f.start, f.end) or body is None or body.type not in FLAT | {"body_statement"} and t != "lambda_literal")
                if not (inline and found):
                    found.append(f)
        stack.extend(n.children)
    return min(found, key=lambda f: f.node.end_byte - f.node.start_byte, default=None)


# ---- control-flow graph ---------------------------------------------------------------
@dataclass
class Step:
    kind: str
    label: str
    start: int
    end: int
    spans: list[tuple[int, int]] = field(default_factory=list)
    waits: bool = False
    node: Node | None = None
    thrown: str = ""


Preds = list[tuple[int, str]]


@dataclass
class Frame:
    kind: str  # loop | switch | block | try | finally
    label: str = ""
    breaks: Preds = field(default_factory=list)
    repeats: Preds = field(default_factory=list)
    handlers: list[tuple[set[str], bool, Preds]] = field(default_factory=list)  # (types, catches everything, incoming)
    entering: Preds = field(default_factory=list)
    pending: dict[tuple, None] = field(default_factory=dict)


def clauses(n: Node) -> list[Node]:
    """The handlers of a ``try``. Scala writes them as the cases of one ``catch``."""
    out = []
    for k in n.named_children:
        if k.type in HANDLERS:
            cases = [c for b in k.named_children if b.type == "case_block" for c in b.named_children if c.type == "case_clause"]
            out += cases or [k]
    return out


class TooLarge(Exception):
    pass


class Builder:
    EXIT = -1

    def __init__(self, language: str, source: bytes, fn: Function):
        self.lang, self.src, self.fn = language, source, fn
        self.steps: list[Step] = []
        self.edges: dict[tuple[int, int, str], bool] = {}  # value: the source step may have stopped half way
        self.frames: list[Frame] = []
        self.label = ""
        self.labels: dict[str, int] = {}
        self.gotos: list[tuple[Preds, str]] = []
        self.notes: dict[str, None] = {}
        self.decisions = 0
        self.dead: list[int] = []

    # -- primitives ------------------------------------------------------
    def add(self, kind: str, label: str, at: Node | tuple[int, int], preds: Preds, spans: list[Node] | None = None) -> int:
        if len(self.steps) >= MAX_STATEMENTS:
            raise TooLarge
        lines = (first_line(at), last_line(at)) if isinstance(at, Node) else at
        spans = [at] if spans is None and isinstance(at, Node) else spans or []
        self.steps.append(Step(kind, squash(label), *lines, [(s.start_byte, s.end_byte) for s in spans], any(self.has(s, AWAIT) for s in spans), at if isinstance(at, Node) else None))
        i = len(self.steps) - 1
        self.join(preds, i)
        return i

    def join(self, preds: Preds, to: int, partial: bool = False) -> None:
        for a, kind in preds:
            key = (a, to, kind)
            self.edges[key] = self.edges.get(key, True) and partial

    def inside(self, n: Node, types: set[str], stop: set[str] = frozenset()) -> list[Node]:
        """Outermost descendants of these types that run as part of ``n`` itself, not in a nested function."""
        out, stack = [], list(reversed(n.children))
        while stack:
            c = stack.pop()
            if c.is_named and c.type in types:
                out.append(c)
            elif c.type not in FUNCTIONS and c.type not in stop and c.type not in TYPES:
                stack.extend(reversed(c.children))
        return out

    def has(self, n: Node, types: set[str]) -> bool:
        return n.is_named and n.type in types or bool(self.inside(n, types))

    def head(self, n: Node, body: Node | None) -> str:
        end = body.start_byte if body is not None and body.start_byte > n.start_byte else n.end_byte
        raw = re.sub(r"\s+", " ", self.src[n.start_byte:end].decode("utf-8", "replace"))
        return re.sub(r"\s*(?:\{|:|->|=>|\bdo|\bthen)\s*$", "", raw.strip())

    # -- leaving the normal path -------------------------------------------
    def leave(self, srcs: Preds, how: str, label: str = "", levels: int = 1, thrown: str = "", partial: bool = False) -> None:
        """Route a jump outwards through the enclosing constructs."""
        kind = EDGE[how]
        out = [(a, kind) for a, _ in srcs]
        for fr in reversed(self.frames):
            if fr.kind == "finally":
                fr.entering += [(a, k, partial) for a, k in out]  # type: ignore[misc]
                fr.pending[(how, label, levels, thrown)] = None
                return
            if fr.kind == "try" and how in ("raise", "maybe"):
                exact = next((h for h in fr.handlers if thrown and thrown in h[0]), None)
                for h in [exact] if exact else fr.handlers:
                    h[2].extend((a, k, partial) for a, k in out)  # type: ignore[misc]
                    if h[1]:
                        return
                if exact:
                    return
            if how in ("break", "continue"):
                fits = fr.kind == "loop" or fr.kind in ("switch", "block") and how == "break" or fr.kind == "switch" and self.lang == "php"
                if fr.kind == "block" and not label or not fits or label and fr.label != label:
                    continue
                if levels > 1:
                    levels -= 1
                    continue
                (fr.repeats if how == "continue" and fr.kind == "loop" else fr.breaks).extend(out)
                return
        if how == "goto":
            self.gotos.append((out, label))
        elif how != "maybe":
            self.join(out, self.EXIT, partial)

    def may_fail(self, i: int, n: Node | None) -> None:
        if n is not None and any(f.kind in ("try", "finally") for f in self.frames) and self.has(n, CALLS | AWAIT | MACROS):
            self.leave([(i, "next")], "maybe", partial=True)

    # -- statements ---------------------------------------------------------
    def block(self, nodes: list[Node], preds: Preds) -> Preds:
        for n in nodes:
            if n.type in COMMENT or n.type in HANDLERS | FINALLY:
                continue
            if not preds and n.type not in FLAT and n.type not in ("empty_statement",):
                self.dead.append(len(self.steps))
            preds = self.stmt(n, preds)
        return preds

    def run(self) -> None:
        fn, body = self.fn, self.fn.body
        head = self.head(fn.node, body)
        entry = self.add("entry", re.sub(r"^\s*(?:@\S+\s+)+", "", head) or fn.name, (fn.start, fn.start), [], [])
        self.steps[entry].spans = [(fn.node.start_byte, body.start_byte if body is not None else fn.node.end_byte)]
        preds: Preds = [(entry, "next")]
        if body is not None:
            expression = body
            if self.lang in ("kotlin", "swift") and body.type == "function_body" and text(body).startswith("=") or body.type == "arrow_expression_clause":
                expression = body.named_children[0]
                preds = self.value_return(expression, preds)
            elif body.type not in FLAT | {"body_statement"}:
                preds = self.value_return(expression, preds)
            else:
                preds = self.stmt(body, preds)
        self.join(preds, self.EXIT)
        for srcs, label in self.gotos:
            to = self.labels.get(label)
            if to is not None and to < len(self.steps):
                self.join([(a, "repeat" if to <= a else "next") for a, _ in srcs], to)
            else:
                self.join(srcs, self.EXIT)

    def value_return(self, n: Node, preds: Preds) -> Preds:
        """The body of a function written as one expression."""
        if n.type in EMBEDDED.get(self.lang, set()):
            return self.stmt(n, preds)
        preds = self.embedded(n, preds)
        self.jump_node("return", n, preds, "return")
        return []

    def embedded(self, n: Node, preds: Preds) -> Preds:
        """Conditions written inside an expression run before the statement that uses their value."""
        types = EMBEDDED.get(self.lang)
        for c in self.inside(n, types) if types else []:
            preds = self.stmt(c, preds)
        return preds

    def jump_node(self, kind: str, n: Node, preds: Preds, how: str, **more) -> None:  # noqa: ANN003
        i = self.add(kind, text(n), n, preds)
        self.steps[i].thrown = more.get("thrown", "")
        if how != "raise":
            self.may_fail(i, n)
        self.leave([(i, "next")], how, **more)

    def stmt(self, n: Node, preds: Preds) -> Preds:
        t = n.type
        if t in COMMENT or not n.is_named or t == "empty_statement":
            return preds
        if t == "label" and self.lang == "kotlin":
            self.label = text(n).strip("@")
            return preds
        if t == "expression_statement" or t == "parenthesized_statements":
            kids = [c for c in n.named_children if c.type not in COMMENT]
            if len(kids) == 1 and self.special(kids[0]):
                return self.stmt(kids[0], preds)
            return self.simple(n, preds)
        if t in ("body_statement", "begin") or t == "try_expression" and self.lang in ("kotlin", "scala") or t in TRIES or t == "do_statement" and self.lang == "swift":
            return self.attempt(n, preds)
        if t in FLAT:
            return self.block(n.named_children, preds)
        if t in IF:
            return self.branch(n, preds)
        if t == "guard_statement":
            return self.guard(n, preds)
        if t in LOOPS and not (t == "for_expression" and self.lang not in ("rust", "scala")):
            return self.loop(n, preds)
        if t in SWITCHES:
            return self.switch(n, preds)
        if t in SCOPED:
            return self.scoped(n, preds)
        if t in PREPROCESSOR:
            return self.preprocessor(n, preds)
        jump = self.jump(n)
        if jump:
            kind, how, more = jump
            preds = self.embedded(n, preds)
            self.jump_node(kind, n, preds, how, **more)
            return []
        if self.lang == "ruby" and t == "call" and (blk := n.child_by_field_name("block")) is not None and text(n.child_by_field_name("method")) in BLOCK_LOOPS:
            return self.loop(n, preds, blk)
        return self.simple(n, preds)

    def special(self, n: Node) -> bool:
        return n.type in IF | LOOPS | SWITCHES | FLAT | BREAKS | CONTINUES or n.type == "try_expression" and self.lang in ("kotlin", "scala") or self.jump(n) is not None

    def jump(self, n: Node) -> tuple[str, str, dict] | None:
        """(node kind, way of leaving, details) for a statement that never continues to the next one."""
        t, raw = n.type, text(n)[:200]
        if t in ("jump_expression", "control_transfer_statement"):
            t = {"return": "return", "throw": "throw_statement", "break": "break", "continu": "continue"}.get(re.match(r"\w{0,7}", raw)[0][:7].rstrip("@"), "")
            if raw.startswith("throw"):
                t = "throw_statement"
        if t in RETURNS or t == "yield_statement" and raw.startswith("yield break"):
            return "return", "return", {}
        if t in THROWS:
            m = re.search(r"(?:raise|throw)\s+(?:new\s+)?([\w.:\\]+)", raw)
            name = re.split(r"\.|::|\\", m[1])[-1] if m else ""
            return "raise", "raise", {"thrown": name if name[:1].isupper() else ""}
        if t in BREAKS or t == "yield_statement" and self.lang == "java" and any(f.kind == "switch" for f in self.frames):
            return "step", "break", self._target(n)
        if t in CONTINUES:
            return "step", "continue", self._target(n)
        if t == "goto_statement":
            return "step", "goto", {"label": raw.replace("goto", "", 1).strip(" ;")}
        if t in CALLS | MACROS or self.lang == "ruby" and t == "identifier" or t in ("exit_statement",):
            name = text(fld(n, "function", "method", "macro")) or (raw.split("(")[0] if t != "macro_invocation" else "")
            if self.lang in ("java", "csharp", "kotlin", "php") or t == "exit_statement":
                name = raw.split("(")[0].strip(" ;")
            if self.lang == "ruby" and name in ("raise", "fail"):
                m = re.match(r"(?:raise|fail)[\s(]+([A-Z][\w:]*)", raw)
                return "raise", "raise", {"thrown": m[1].split("::")[-1] if m else "RuntimeError" if re.match(r"\w+[\s(]+[\"']", raw) else ""}
            if self.lang == "lua" and name == "error" or self.lang == "swift" and name in ("fatalError", "preconditionFailure"):
                return "raise", "raise", {}
            if self.lang in ("go", "rust") and PANIC.match(name) and (self.lang == "go" or t in MACROS):
                return "raise", "raise", {}
            if self.lang == "python" and name in ("abort", "flask.abort", "werkzeug.exceptions.abort"):
                return "raise", "raise", {"thrown": "HTTPException"}  # Flask: abort(404) raises, it does not end the process
            if QUIT.match(name) and (name not in ("exit", "abort", "quit", "die", "_exit") or self.lang in ("c", "cpp", "php", "ruby", "python")):
                return ("raise", "raise", {"thrown": "SystemExit"}) if self.lang == "python" and name != "os._exit" else ("return", "return", {})
        return None

    def _target(self, n: Node) -> dict:
        raw = text(n)
        if self.lang == "php":
            m = re.search(r"\d+", raw)
            return {"levels": int(m[0]) if m else 1}
        if self.lang == "kotlin":
            m = re.search(r"@(\w+)", raw)
            return {"label": m[1] if m else ""}
        lab = fld(n, "label") or next((c for c in n.named_children if c.type in ("label", "label_name", "statement_identifier") or self.lang == "java" and c.type == "identifier" and n.type != "yield_statement"), None)
        return {"label": text(lab).lstrip("'")}

    def simple(self, n: Node, preds: Preds) -> Preds:
        t = n.type
        if self.lang == "rust" and t == "let_declaration" and (other := n.child_by_field_name("alternative")) is not None:
            self.decisions += 1
            head = [c for c in n.named_children if c != other]
            preds = self.embedded(n.child_by_field_name("value") or n, preds)
            i = self.add("branch", self.src[n.start_byte:other.start_byte].decode("utf-8", "replace").strip().removesuffix("else").strip(), (first_line(n), last_line(head[-1])), preds, head)
            return [(i, "true"), *self.stmt(other, [(i, "false")])]
        if t in FUNCTIONS or t in TYPES:
            return [(self.add("step", self.head(n, _body(n)) or text(n), n, preds), "next")]
        preds = self.embedded(n, preds)
        jumps = self.inside(n, {"jump_expression"} | THROWS | (RETURNS if self.lang in ("ruby", "rust") else set()), EMBEDDED.get(self.lang, set())) if self.lang in ("kotlin", "csharp", "php", "ruby", "rust") else []
        jumps = [j for j in jumps if self.jump(j)]
        if jumps:  # for example: val x = y ?: return
            self.decisions += len(jumps)
            i = self.add("branch", text(n), n, preds)
            self.may_fail(i, n)
            for j in jumps:
                self.stmt(j, [(i, "false")])
            return [(i, "true")]
        i = self.add("step", text(n), n, preds)
        self.may_fail(i, n)
        if t == "defer_statement":
            self.notes.setdefault("A deferred call is shown where it is registered. It runs when the function returns.")
        if self.lang == "rust" and self.has(n, {"try_expression"}):
            self.leave([(i, "next")], "return", partial=True)
            self.notes.setdefault("A line with ? leaves the function early when the result is an error.")
        if t == "fallthrough_statement":
            return [(i, "fall")]
        return [(i, "next")]

    def scoped(self, n: Node, preds: Preds) -> Preds:
        t = n.type
        if t in ("labeled_statement", "labelled_statement"):
            name = text(fld(n, "label") or n.named_children[0]).strip(":")
            self.label = name
            self.labels[name] = len(self.steps)
            inner = [c for c in n.named_children if c != fld(n, "label") and c.type not in COMMENT][0 if fld(n, "label") is not None else 1:]
            if inner and inner[0].type in LOOPS | SWITCHES:
                return self.block(inner, preds)
            self.label = ""
            fr = Frame("block", name)
            self.frames.append(fr)
            if not preds:  # the label may still be reached with goto
                preds = []
            preds = self.block(inner, preds)
            self.frames.pop()
            return preds + fr.breaks
        body = _body(n) or fld(n, "body")
        if body is None and n.named_children:
            body = n.named_children[-1] if t in ("using_statement", "lock_statement", "fixed_statement") else None
        heads = [c for c in n.named_children if c != body and c.type not in COMMENT]
        i = self.add("step", self.head(n, body), (first_line(n), last_line(heads[-1]) if heads else first_line(n)), preds, heads)
        for h in heads:
            self.may_fail(i, h)
        return self.stmt(body, [(i, "next")]) if body is not None else [(i, "next")]

    def preprocessor(self, n: Node, preds: Preds) -> Preds:
        self.notes.setdefault("Preprocessor conditions depend on how the code is built, so both sides are shown.")
        cond, other = fld(n, "condition", "name"), fld(n, "alternative")
        inner = [c for c in n.named_children if c not in (cond, other)]
        if n.type == "preproc_else":
            return self.block(inner, preds)
        i = self.add("branch", text(n).split("\n", 1)[0], (first_line(n), first_line(n)), preds, [])
        out = self.block(inner, [(i, "true")])
        return out + (self.stmt(other, [(i, "false")]) if other is not None else [(i, "false")])

    # -- conditions -----------------------------------------------------------
    def guard(self, n: Node, preds: Preds) -> Preds:
        """``guard x else { return }`` in Swift: the block runs when the condition does not hold, and always leaves."""
        inner = next((c for c in n.named_children if c.type == "statements"), None)
        heads = [c for c in n.named_children if c != inner and c.type not in COMMENT and c.type != "else"]
        self.decisions += 1
        i = self.add("branch", re.sub(r"^guard\b", "if", self.head(n, next((c for c in n.children if c.type == "else"), inner))), heads[0] if heads else n, preds, heads)
        for h in heads:
            self.may_fail(i, h)
        out = self.block(inner.named_children, [(i, "false")]) if inner is not None else []
        return [(i, "true"), *out]

    def branch(self, n: Node, preds: Preds, joined: bool = False) -> Preds:
        cond, body = fld(n, "condition"), fld(n, "consequence", "body")
        init = fld(n, "initializer")
        others = n.children_by_field_name("alternative")
        if self.lang == "swift":
            parts = [c for c in n.named_children if c.type in ("statements", "if_statement", "else")]
            cut = next((k for k, c in enumerate(parts) if c.type == "else"), len(parts))
            body, others = next((c for c in parts[:cut] if c.type == "statements"), None), [c for c in parts[cut:] if c.type != "else"]
        if init is not None:
            preds = self.simple(init, preds)
        if cond is None:
            cond = next((c for c in n.named_children if c not in (body, init) and c.type not in COMMENT), None)
        if body is None and n.type in ELIF:
            body = next((c for c in n.named_children if c != cond and c not in others), None)
        if cond is not None:
            preds = self.embedded(cond, preds)
        self.decisions += 1
        word = "unless" if n.type.startswith("unless") else "if"
        i = self.add("branch", f"{word} {self.bare(cond)}", cond if cond is not None else n, preds)
        self.may_fail(i, cond)
        if self.lang == "rust" and cond is not None and self.has(cond, {"try_expression"}):
            self.leave([(i, "next")], "return", partial=True)
        done = self.stmt(body, [(i, "true")]) if body is not None else [(i, "true")]
        rest: Preds = [(i, "false")]
        for alt in others:
            if alt.type in ELIF:
                more = self.branch(alt, rest, True)
                rest = self._false
                done += more
            else:
                done += self.stmt(alt, rest)
                rest = []
        if joined:
            self._false = rest
            return done
        return done + rest

    def bare(self, n: Node | None) -> str:
        raw = squash(text(n), 90)
        return raw[1:-1].strip() if raw.startswith("(") and raw.endswith(")") and n is not None and n.type in ("parenthesized_expression", "condition_clause") else raw

    # -- loops -------------------------------------------------------------------
    def loop(self, n: Node, preds: Preds, blk: Node | None = None) -> Preds:
        t, label = n.type, self.label
        self.label = ""
        lab = next((c for c in n.named_children if c.type == "label"), None)
        if lab is not None:
            label = text(lab).strip("':")
        body = blk or fld(n, "body") or next((c for c in reversed(n.named_children) if c.type in FLAT), None)
        kids = [c for c in n.named_children if c not in (body, lab) and c.type not in COMMENT and c.type not in ("else_clause",)]
        self.decisions += 1
        fr = Frame("loop", label)
        if t in BOTTOM_TESTED or t in MODIFIER_LOOPS and body is not None and body.type == "begin":
            cond = fld(n, "condition") or next((c for c in kids), None)
            top = len(self.steps)
            self.frames.append(fr)
            ends = self.stmt(body, preds) if body is not None else preds
            self.frames.pop()
            word = "until" if "until" in t or t == "repeat_statement" else "while"
            i = self.add("loop", f"{word} {self.bare(cond)}", cond if cond is not None else n, ends + [(a, "next") for a, _ in fr.repeats])
            self.may_fail(i, cond)
            self.join([(i, "repeat")], min(top, i))
            return ([] if self.always(cond) else [(i, "done")]) + fr.breaks
        clause = next((c for c in kids if c.type == "for_clause"), n)
        init = [*clause.children_by_field_name("initializer"), *clause.children_by_field_name("init"), *clause.children_by_field_name("initialize")]
        step = [*clause.children_by_field_name("update"), *clause.children_by_field_name("increment")]
        cond = fld(clause, "condition") if t in ("for_statement",) and self.lang not in ("python", "kotlin") else None
        counted = self.lang in JS | {"java", "go", "csharp", "c", "cpp", "php"} and t == "for_statement" and (clause is not n or self.lang != "go")
        if counted:
            for x in init:
                if x.is_named and x.type != "empty_statement":
                    preds = self.simple(x, preds)
            heads = [cond] if cond is not None and cond.is_named and cond.type != "empty_statement" else []
            title = f"for {self.bare(heads[0])}" if heads else "for ever"
            endless = not heads or self.always(heads[0])
        elif t == "loop_expression" or t == "for_statement" and self.lang == "go" and not kids or blk is not None and text(n.child_by_field_name("method")) == "loop":
            heads, title, endless = [], "repeat for ever", True
        else:
            heads = [c for c in n.named_children if c != body and c not in (lab,) and c.type not in COMMENT and c.type != "else_clause"]
            title = self.head(n, body)
            if t in MODIFIER_LOOPS:
                heads = [fld(n, "condition")]
                title = f"{t.split('_')[0]} {text(heads[0])}"
            if blk is not None:
                params = blk.child_by_field_name("parameters")
                heads += [params] if params is not None else []
            title = re.sub(r"^(while|until|if)\s*\((.*)\)$", r"\1 \2", title)
            title = re.sub(r"^'?\w+:\s*(?=for|while|loop)", "", title)
            endless = t.startswith("while") and self.always(heads[0] if heads else None)
            step = []
        for h in heads:
            preds = self.embedded(h, preds)
        i = self.add("loop", title, (first_line(n), last_line(heads[-1]) if heads and t not in MODIFIER_LOOPS else first_line(n)), preds, heads)
        for h in heads:
            self.may_fail(i, h)
        self.frames.append(fr)
        if blk is not None:
            body = blk.child_by_field_name("body")
        ends = self.stmt(body, [(i, "true")]) if body is not None else [(i, "true")]
        self.frames.pop()
        step = [s for s in step if s.is_named]
        if step:
            j = self.add("step", ", ".join(text(s) for s in step), (first_line(step[0]), last_line(step[-1])), ends + fr.repeats, step)
            self.join([(j, "repeat")], i)
        else:
            self.join([(a, "repeat" if k == "next" or a == i else k) for a, k in ends] + fr.repeats, i)
        out: Preds = [] if endless else [(i, "done")]
        other = next((c for c in n.children_by_field_name("alternative")), None) if self.lang == "python" else None
        if other is not None:
            out = self.stmt(other, out)
        return out + fr.breaks

    @staticmethod
    def always(cond: Node | None) -> bool:
        return cond is not None and text(cond).strip("() ;") in ("true", "True", "1", "TRUE")

    # -- switch -------------------------------------------------------------------
    def switch(self, n: Node, preds: Preds) -> Preds:
        label, self.label = self.label, ""
        body = fld(n, "body") or n
        subject = fld(n, "value", "subject", "condition", "expr") or next((c for c in n.named_children if c.type == "when_subject"), None)
        if subject is None and self.lang == "csharp":
            subject = n.named_children[0]
        cases = [c for c in (body.named_children if body is not n else n.named_children) if c.type in CASES or c.type == "else"]
        if body is not n and self.lang in ("c", "cpp", "php"):
            cases = [c for c in body.named_children if c.type in CASES]
        alias = fld(n, "alias")
        if (init := fld(n, "initializer")) is not None:
            preds = self.simple(init, preds)
        word = re.match(r"\w+", text(n))[0] if self.lang not in ("csharp", "scala") or n.type == "switch_statement" else "match" if self.lang == "scala" else "switch"
        heads = [x for x in (alias, subject) if x is not None]
        i = self.add("branch", f"{word} {self.bare(subject)}" if subject is not None else word, (first_line(n), last_line(subject) if subject is not None else first_line(n)), preds, heads)
        for h in heads:
            self.may_fail(i, h)
        fr = Frame("switch", label)
        breakable = self.lang not in ("python", "rust", "kotlin", "ruby", "scala")
        if breakable:
            self.frames.append(fr)
        ends: Preds = []
        fall: Preds = []
        default = False
        for c in cases:
            heads, inner, whole = self.case_parts(c)
            raw = text(c).lstrip()
            other = c.type in ("else", "switch_default", "default_case", "default_statement", "match_default_expression", "switch_statement_default") or bool(re.match(r"(default\b|else\b|case\s+_\s*(:|=>)|_\s*(=>|,))", raw))
            default = default or other
            if not other:
                self.decisions += 1
            title = squash(raw, 90).rstrip(",") if whole else self.head(c, inner[0] if inner else None)
            end = last_line(c) if whole else last_line(heads[-1]) if heads else first_line(c)
            j = self.add("step", title or "default", (first_line(c), end), [(i, "false" if other else "true")], [c] if whole else heads)
            if whole:
                self.may_fail(j, c)
            out = self.block(inner, fall + [(j, "next")]) if inner and not whole else fall + [(j, "next")]
            fall = []
            if self.lang == "go":
                fall = [(a, "next") for a, k in out if k == "fall"]
                ends += [(a, k) for a, k in out if k != "fall"]
            elif self.lang in FALLTHROUGH and c.type not in ("switch_rule", "switch_expression_arm", "match_conditional_expression", "match_default_expression"):
                fall = out
            else:
                ends += out
        if breakable:
            self.frames.pop()
        exhaustive = n.type in ("match_expression", "select_statement", "case_match") or n.type in ("switch_expression", "when_expression") and n.parent is not None and n.parent.type not in ("expression_statement", "block", "statements", "switch_block_statement_group")
        out = ends + fall + fr.breaks
        return out if default or exhaustive else [*out, (i, "false")]

    def case_parts(self, c: Node) -> tuple[list[Node], list[Node], bool]:
        """(pattern and guard, statements, whether the case is one plain expression shown as a single node)."""
        kids = [k for k in c.named_children if k.type not in COMMENT]
        t = c.type
        if t in ("switch_expression_arm", "match_conditional_expression", "match_default_expression", "match_arm", "switch_rule", "when_entry"):
            value = fld(c, "value", "return_expression") or (kids[-1] if kids else None)
            if value is None:
                return kids, [], False
            heads = [k for k in kids if k != value]
            inner = value
            while inner.type in ("control_structure_body", "expression_statement", "statements") and inner.named_child_count == 1:
                inner = inner.named_children[0]
            plain = inner.type not in FLAT and not self.special(inner) and not (self.lang == "kotlin" and inner.type in ("assignment",)) and not self.inside(inner, EMBEDDED.get(self.lang, set()))
            return (kids if plain else heads), ([] if plain else [value]), plain
        if t == "else":
            return [], kids, False
        bodies = [*c.children_by_field_name("consequence"), *c.children_by_field_name("body")]
        if not bodies:
            heads = [*c.children_by_field_name("value"), *c.children_by_field_name("type"), *c.children_by_field_name("communication"), *c.children_by_field_name("pattern")]
            heads += [k for k in kids if k.type in ("switch_label", "when_clause", "discard", "switch_pattern", "default_keyword", "case_builtin", "guard", "where_clause") or k.type.endswith("_pattern")]
            return [h for h in heads if h.is_named], [k for k in kids if k not in heads], False
        return [k for k in kids if k not in bodies], [b for b in bodies if b.is_named], False

    # -- errors ------------------------------------------------------------------------
    def attempt(self, n: Node, preds: Preds) -> Preds:
        kids = [k for k in n.named_children if k.type not in COMMENT]
        catches = clauses(n)
        if self.lang == "dart":
            return self.attempt_dart(n, preds)
        final = next((k for k in kids if k.type in FINALLY), None)
        if not catches and final is None and n.type in ("begin", "body_statement"):
            return self.block(kids, preds)
        otherwise = next((k for k in kids if k.type in ("else_clause", "else")), None)
        body = [k for k in kids if k.type not in HANDLERS and k not in catches and k not in (final, otherwise)]
        last = Frame("finally")
        if final is not None:
            self.frames.append(last)
        guard = Frame("try", handlers=[(*self.caught(c), []) for c in catches])
        self.frames.append(guard)
        first = len(self.steps)
        for part in body:
            if part.type == "resource_specification":
                for r in part.named_children:
                    preds = self.simple(r, preds)
            else:
                preds = self.stmt(part, preds)
        if len(self.steps) > first and not any(h[2] for h in guard.handlers) and catches:  # nothing visible can fail, but the handler exists
            self.leave([(first, "next")], "maybe", partial=True)
        self.frames.pop()
        if otherwise is not None:
            preds = self.stmt(otherwise, preds)
        for c, (_, _, came) in zip(catches, guard.handlers, strict=True):
            self.decisions += 1
            inner = fld(c, "body") or next((k for k in reversed(c.named_children) if k.type in FLAT), None)
            heads = [k for k in c.named_children if k != inner and k.type not in COMMENT]
            i = self.add("handler", self.head(c, inner), (first_line(c), last_line(heads[-1]) if heads else first_line(c)), [], heads)
            self.steps[i].node = c
            for a, kind, partial in came:  # type: ignore[misc]
                self.join([(a, kind)], i, partial)
            preds = preds + (self.stmt(inner, [(i, "next")]) if inner is not None else [(i, "next")])
        if final is None:
            return preds
        self.frames.pop()
        i = self.add("step", "ensure" if self.lang == "ruby" else "finally", (first_line(final), first_line(final)), preds, [])
        for a, kind, partial in last.entering:  # type: ignore[misc]
            self.join([(a, kind)], i, partial)
        inner = fld(final, "body")
        out = self.stmt(inner, [(i, "next")]) if inner is not None else self.block(final.named_children, [(i, "next")])
        for how, label, levels, thrown in last.pending:
            self.leave(out, "raise" if how == "maybe" else how, label=label, levels=levels, thrown=thrown)
        return out if preds else []

    def attempt_dart(self, n: Node, preds: Preds) -> Preds:
        """Dart writes ``on Type catch (e) { }`` as loose parts of the statement, so the handlers are put together here."""
        kids = [k for k in n.named_children if k.type not in COMMENT]
        final = next((k for k in kids if k.type in FINALLY), None)
        rest = [k for k in kids[1:] if k != final]
        groups: list[list[Node]] = [[]]
        for k in rest:
            groups[-1].append(k)
            if k.type == "block":
                groups.append([])
        groups = [x for x in groups if x and x[-1].type == "block"]
        last = Frame("finally")
        if final is not None:
            self.frames.append(last)
        guard = Frame("try", handlers=[({text(k).split("<")[0] for k in x if k.type == "type_identifier"}, not any(k.type == "type_identifier" for k in x), []) for x in groups])
        self.frames.append(guard)
        first = len(self.steps)
        preds = self.stmt(kids[0], preds)
        if len(self.steps) > first and groups:  # calls are not one node in this syntax tree, so any step may fail
            for i in range(first, len(self.steps)):
                self.leave([(i, "next")], "maybe", partial=True)
        self.frames.pop()
        for x, (_, _, came) in zip(groups, guard.handlers, strict=True):
            self.decisions += 1
            i = self.add("handler", " ".join(text(k) for k in x[:-1]) or "catch", (first_line(x[0]), first_line(x[-1])), [], x[:-1])
            for a, kind, partial in came:  # type: ignore[misc]
                self.join([(a, kind)], i, partial)
            preds = preds + self.stmt(x[-1], [(i, "next")])
        if final is None:
            return preds
        self.frames.pop()
        i = self.add("step", "finally", (first_line(final), first_line(final)), preds, [])
        for a, kind, partial in last.entering:  # type: ignore[misc]
            self.join([(a, kind)], i, partial)
        out = self.block(final.named_children, [(i, "next")])
        for how, label, levels, thrown in last.pending:
            self.leave(out, "raise" if how == "maybe" else how, label=label, levels=levels, thrown=thrown)
        return out if preds else []

    def caught(self, c: Node) -> tuple[set[str], bool]:
        inner = fld(c, "body") or next((k for k in reversed(c.named_children) if k.type in FLAT), None)
        head = re.sub(r"^\s*(except\*?|catch|rescue)\b", "", self.head(c, inner))
        if self.lang in JS:
            return set(), True
        if self.lang == "scala":
            head = re.sub(r"^\s*case\b", "", text(fld(c, "pattern")))
            return ({re.split(r"\.", x)[-1] for x in re.findall(r"[A-Z][\w.]*", head)}, not re.search(r"[A-Z]", head) and fld(c, "guard") is None) if not re.search(r"\b(Throwable|Exception)\b", head) else (set(re.findall(r"[A-Z]\w*", head)), True)
        if self.lang == "swift":
            named = re.findall(r"(?:as\s+)?([A-Z]\w*)", head)
            return set(named), not named
        head = re.split(r"\bas\b|=>|\bwhen\b", head)[0]
        head = head.split(":", 1)[1] if self.lang == "kotlin" and ":" in head else head
        names = set(re.findall(r"\.\.\.|\\?[A-Za-z_][\w.]*(?:::\w+)*", head))
        filtered = any(k.type == "catch_filter_clause" for k in c.named_children)
        return {re.split(r"\.(?!\.)|::|\\", x)[-1] or x for x in names}, not filtered and (not names or bool(names & CATCH_ALL))

    # -- result ----------------------------------------------------------------------------
    def complexity(self) -> int:
        """Decisions plus one. Nested functions have a complexity of their own."""
        extra = 0
        stack = [self.fn.body] if self.fn.body is not None else []
        while stack:
            n = stack.pop()
            if n.type in FUNCTIONS or n.type in TYPES:
                continue
            if n.type in ("conditional_expression", "ternary_expression", "conditional", "for_in_clause", "if_clause", "elvis_expression"):
                extra += 1
            elif not n.is_named and n.type in ("&&", "||", "and", "or") and n.parent is not None and n.parent.type in ("binary_expression", "boolean_operator", "binary", "conjunction_expression", "disjunction_expression", "let_chain"):
                extra += 1
            stack.extend(n.children)
        return 1 + self.decisions + extra


def _reachable(b: Builder) -> set[int]:
    nxt = defaultdict(list)
    for a, c, _ in b.edges:
        nxt[a].append(c)
    seen, stack = {0}, [0]
    while stack:
        for c in nxt[stack.pop()]:
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def _refuse(language: str) -> str:
    lang = BY_ID.get(language)
    return f"Flow inside functions is not worked out for {lang.name if lang else 'this kind of file'} yet."


def _locate(language: str, source: bytes, line: int) -> tuple[Function | None, str, Node | None]:
    if language not in SUPPORTED + CONTROL_ONLY:
        return None, _refuse(language), None
    tree = parse_tree(language, source)
    if tree is None:
        return None, "This file is too large to analyse.", None
    fn = find_function(tree.root_node, language, line)
    return fn, "" if fn else "This line is not inside a function with a body.", tree.root_node


def _prepare(language: str, source: bytes, fn: Function) -> Builder | None:
    b = Builder(language, source, fn)
    try:
        b.run()
    except (TooLarge, RecursionError):
        return None
    return b


def control_flow(language: str, source: bytes, line: int) -> dict:
    """The control-flow graph of the function around a line. ``function`` tells the caller which one it was."""
    empty = {"supported": False, "reason": "", "complexity": 0, "truncated": False, "notes": [], "nodes": [], "edges": [], "function": None}
    fn, reason, _ = _locate(language, source, line)
    if fn is None:
        return empty | {"reason": reason}
    about = {"name": fn.name, "start": fn.start, "end": fn.end}
    b = _prepare(language, source, fn)
    if b is None:
        return empty | {"reason": "This function is too large or too deeply nested to draw.", "function": about}
    live = _reachable(b)
    notes = list(b.notes)
    if fn.unnamed:
        notes.append(f"This is an unnamed function on lines {fn.start} to {fn.end}.")
    dead = sorted({b.steps[i].start for i in b.dead if i not in live and i < len(b.steps)})
    if dead:
        notes.append(f"Nothing leads to line {', '.join(map(str, dead[:5]))}, so the code there never runs.")
    if b.EXIT not in live:
        notes.append("No path reaches the end of this function: it repeats until something stops it from outside.")
    if any(s.waits for i, s in enumerate(b.steps) if i in live):
        notes.append("At each await the function pauses and other work can run.")
    if fn.node.has_error:
        notes.append("The parser did not recognise part of this function, so steps may be missing.")
    groups, truncated = _shorten(b, live, notes)
    names: dict[int, str] = {}
    nodes = []
    for members in groups:
        ident = f"n{len(nodes) + 1}"
        for m in members:
            names[m] = ident
        a, z = b.steps[members[0]], b.steps[members[-1]]
        nodes.append({"id": ident, "kind": a.kind, "label": a.label + (f" … and {len(members) - 1} more step{'s' if len(members) > 2 else ''}" if len(members) > 1 else ""), "start": a.start, "end": max(a.end, z.end)})
    names[b.EXIT] = f"n{len(nodes) + 1}"
    nodes.append({"id": names[b.EXIT], "kind": "exit", "label": "end", "start": fn.end, "end": fn.end})
    edges: dict[tuple, None] = {}
    for a, c, kind in b.edges:
        if a in live and a in names and c in names and (names[a] != names[c] or a == c or kind == "repeat"):
            edges[(names[a], names[c], "next" if kind == "fall" else kind)] = None
    return {"supported": True, "reason": "", "complexity": b.complexity(), "truncated": truncated, "notes": notes, "nodes": nodes, "edges": [{"source": a, "target": c, "kind": k} for a, c, k in edges], "function": about}


def _shorten(b: Builder, live: set[int], notes: list[str]) -> tuple[list[list[int]], bool]:
    """Join straight runs of statements in long functions, then cut what is still too much and say so."""
    order = [i for i in range(len(b.steps)) if i in live]
    groups = [[i] for i in order]
    if len(order) > MERGE_ABOVE:
        out, into = defaultdict(list), defaultdict(list)
        for a, c, kind in b.edges:
            if a in live:
                out[a].append((c, kind))
                into[c].append(a)
        groups = []
        for i in order:
            prev = groups[-1][-1] if groups else None
            if prev is not None and b.steps[prev].kind == b.steps[i].kind == "step" and not b.steps[prev].waits and not b.steps[i].waits and out[prev] == [(i, "next")] and into[i] == [prev]:
                groups[-1].append(i)
            else:
                groups.append([i])
        if len(groups) < len(order):
            notes.append("Straight runs of statements are joined into one step because the function is long.")
    if len(groups) <= MAX_NODES:
        return groups, False
    cut = b.steps[groups[MAX_NODES][0]].start
    notes.append(f"The function has {len(groups)} steps. The first {MAX_NODES} are shown, up to about line {cut}.")
    return groups[:MAX_NODES], True


# ---- variables --------------------------------------------------------------------------
IDENT = {"identifier", "simple_identifier", "variable_name", "shorthand_property_identifier_pattern", "shorthand_property_identifier", "shorthand_field_identifier", "instance_variable", "class_variable", "global_variable",
         "interpolated_identifier"}
MEMBER = {"attribute", "member_expression", "field_expression", "selector_expression", "member_access_expression", "field_access", "navigation_expression", "directly_assignable_expression", "dot_index_expression", "method_index_expression"}
INDEXED = {"bracket_index_expression", "subscript", "subscript_expression", "index_expression", "element_reference", "indexing_expression", "element_access_expression", "array_access", "pointer_expression"}
OWN_FIELD = re.compile(r"^(?:self|this|\$this)(?:\.|->|\?\.)#?\w+$")
FUNCTION_SCOPED = {"python", "ruby", "php"}
SCOPES = {"block", "statement_block", "compound_statement", "statements", "control_structure_body", "function_body", "lambda_literal", "catch_block", "when_entry", "for_statement", "for_in_statement", "enhanced_for_statement",
          "foreach_statement", "for_range_loop", "for_expression", "if_statement", "while_statement", "catch_clause", "switch_body", "switch_block", "switch_statement", "expression_switch_statement", "type_switch_statement", "expression_case",
          "type_case", "communication_case", "default_case", "match_arm", "using_statement", "try_with_resources_statement", "switch_expression_arm", "fixed_statement"}
COMPREHENSION = {"list_comprehension", "set_comprehension", "dictionary_comprehension", "generator_expression"}
DECLARES = {"variable_declarator", "init_declarator", "short_var_declaration", "var_spec", "const_spec", "let_declaration", "property_declaration", "resource", "val_definition", "var_definition"}
ASSIGNS = {"assignment", "assignment_expression", "assignment_statement", "reference_assignment_expression"} | (AUG - {"compound_assignment_expr"}) | {"compound_assignment_expr"}
BUMPS = {"update_expression", "postfix_unary_expression", "prefix_unary_expression", "postfix_expression", "prefix_expression", "inc_statement", "dec_statement"}
SKIP_FIELDS = {"type", "return_type", "result", "returns", "type_arguments", "type_parameters", "label", "attribute", "field"}
ARGUMENTS = {"arguments", "argument_list", "value_arguments", "token_tree"}
MUTATORS = re.compile(r"^(append\w*|push\w*|add\w*|insert\w*|extend|pop\w*|remove\w*|update|clear|set\w*|put\w*|sort\w*|reverse|delete\w*|write\w*|discard|shift|unshift|splice|fill|retain|truncate|drain|enqueue|dequeue|offer|poll|merge!|concat|\w+!|<<)$")
SHARED = JS | {"python", "java", "csharp", "kotlin", "ruby", "php"}  # assigning an object copies a reference


@dataclass
class Event:
    name: str
    at: int  # position in the file
    when: int  # position at which it takes effect
    line: int
    action: str  # define | change | use
    kind: str
    origin: list[str] = field(default_factory=list)
    sure: bool = True
    nested: tuple[int, int] | None = None
    copy: str = ""  # the variable this definition is a plain copy of
    argument: dict | None = None
    key: str = ""
    node: Node | None = None
    value: Node | None = None  # the expression whose value this definition receives
    part: str = ""  # field of that value which is taken, or field of the variable which is written


class Variables:
    """Every place in a function where a variable gets a value, changes or is read."""

    def __init__(self, language: str, fn: Function):
        self.lang, self.fn = language, fn
        self.events: list[Event] = []
        self.scopes: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
        self.nested: tuple[int, int] | None = None
        self.owner = fn.node  # innermost function being read
        self.params: list[str] = []
        self.slots: dict[str, tuple[int, str]] = {}  # parameter name -> (position, field of the argument)
        self.free: set[str] = set()  # declared global or nonlocal

    def collect(self) -> list[Event]:
        self.parameters(self.fn.node)
        if self.fn.body is not None:
            self.visit(self.fn.body)
        for e in self.events:
            e.key = self.resolve(e.name, e.at if e.action == "use" else max(e.at, e.when - 1), e.action != "use")
        inner = [e for e in self.events if e.nested and "#" in e.key and self._within(e)]
        gone = {id(e) for e in inner}
        self.events = [e for e in self.events if id(e) not in gone]
        for e in self.events:
            if e.nested:
                e.sure = False
                e.action = "change" if e.action == "define" else e.action
        return self.events

    def _within(self, e: Event) -> bool:
        start = int(e.key.rsplit("#", 1)[1])
        return e.nested[0] <= start < e.nested[1]  # type: ignore[index]

    # -- scopes ---------------------------------------------------------------
    def declare(self, n: Node, name: str, scope: Node, since: int) -> None:
        a, b = scope.start_byte, scope.end_byte
        if scope.type == "let_condition":
            home = scope.parent
            while home is not None and home.type not in ("if_expression", "while_expression", "match_arm"):
                home = home.parent
            if home is not None:
                last = fld(home, "consequence", "body")
                b = last.end_byte if last is not None else home.end_byte
        self.scopes[name].append((a, b, since))

    def scope_of(self, n: Node) -> Node:
        p = n.parent
        while p is not None and p != self.owner:
            if p.parent == self.owner and p.type in FLAT:
                break  # parameters and the outermost block share one scope
            if p.type in SCOPES or p.type == "let_condition":
                return p
            p = p.parent
        return self.owner

    def resolve(self, name: str, at: int, defining: bool = False) -> str:
        if OWN_FIELD.match(name) or name.startswith("@"):
            return name
        fits = [(b - a, a) for a, b, since in self.scopes.get(name, ()) if a <= at < b and (since <= at or defining)]
        return f"{name}#{min(fits)[1]}" if fits else name

    # -- recording ---------------------------------------------------------------
    def name_of(self, n: Node) -> str:
        return text(n).split("\n")[0]

    def define(self, n: Node, kind: str, when: int, origin: list[str], scope: Node | None = None, sure: bool = True, copy: str = "", weak: bool = False, value: Node | None = None, part: str = "") -> None:
        name = self.name_of(n)
        if name in ("_", "self", "this", "", "$this"):
            return
        if scope is not None:
            self.declare(n, name, scope, self.owner.start_byte if kind == "parameter" or self.lang in FUNCTION_SCOPED | JS else when)
        elif self.lang in FUNCTION_SCOPED and not weak and name not in self.free and not name.startswith("@") and n.type in IDENT:
            home = self.owner
            if not any(a <= n.start_byte < b for a, b, _ in self.scopes.get(name, ())):
                self.declare(n, name, home, home.start_byte)
        self.events.append(Event(name, n.start_byte, when, first_line(n), "change" if weak else "define", kind, origin, sure, self.nested, copy, node=n, value=value, part=part))

    def use(self, n: Node) -> None:
        kind, arg = self.role(n)
        self.events.append(Event(self.name_of(n), n.start_byte, n.start_byte, first_line(n), "use", kind, nested=self.nested, argument=arg, node=n))

    def role(self, n: Node) -> tuple[str, dict | None]:
        """What a value is used for: the innermost construct around it decides."""
        c, p = n, n.parent
        while p is not None and c != self.fn.body:
            t = p.type
            if t in ARGUMENTS and p.parent is not None and p.parent.type not in RETURNS:
                return "argument", self.argument(p, c, n)
            if t in ARGUMENTS and self.lang == "ruby":
                return "returned", None
            if p.child_by_field_name("condition") == c or t in IF | {"while_statement", "when_subject", "case_guard", "if_clause"} and c.type not in FLAT:
                return "condition", None
            if t in SWITCHES and c.type not in CASES and c.type not in FLAT and c.type not in ("switch_block", "match_block"):
                return "condition", None
            if t in RETURNS or t == "jump_expression" and text(p).startswith("return") or t == "arrow_expression_clause":
                return "returned", None
            if t in AUG | BUMPS:
                return "update" if fld(p, "left", "argument") in (c, None) else "read", None
            if t.endswith("_statement") or t in FLAT or t in FUNCTIONS or t == "body_statement":
                break
            c, p = p, p.parent
        if p is not None and self.lang in VALUES and p == self.fn.body and c == p.named_children[-1] and not c.type.endswith(("_statement", "_declaration")) and c.type not in ASSIGNS:
            return "returned", None
        if self.fn.body is not None and self.fn.body.type not in FLAT | {"body_statement"} and self.fn.body.start_byte <= n.start_byte:
            return "returned", None
        return "read", None

    def argument(self, args: Node, part: Node, ident: Node) -> dict | None:
        call = args.parent
        if call is not None and call.type == "call_suffix":
            call = call.parent
        if call is None or args.type == "token_tree":
            return None
        callee = fld(call, "function", "method", "name", "constructor", "type") or (call.named_children[0] if call.named_children else None)
        name = re.split(r"\.|::|->|\?\.|\\", re.sub(r"<.*>|\(.*\)", "", text(callee), flags=re.S))[-1].strip()
        items = [a for a in args.named_children if a.type not in COMMENT]
        index = items.index(part) if part in items else 0
        named = fld(part, "name", "key") if part.type in ("keyword_argument", "named_argument", "pair", "argument") else None
        if part.type == "value_argument" and any(c.type == "=" for c in part.children):
            named = part.named_children[0]
        spread = any("spread" in a.type or "splat" in a.type or a.type == "variadic_argument" for a in items[: index + 1])
        return {"callee": name, "line": (callee.end_point[0] if callee is not None else call.start_point[0]) + 1, "index": index, "keyword": text(named).rstrip(":") if named is not None else "", "spread": spread}

    # -- targets --------------------------------------------------------------------
    def targets(self, n: Node | None) -> list[tuple[Node, bool]]:
        """(name node, whether it is bound anew). A changed attribute or element gives its owner and False."""
        if n is None:
            return []
        t = n.type
        if t == "directly_assignable_expression" and n.named_child_count == 1:
            return self.targets(n.named_children[0])
        if t in IDENT:
            return [(n, True)] if not (self.lang == "rust" and text(n)[:1].isupper()) else []
        if t in MEMBER | INDEXED and not (t == "directly_assignable_expression" and n.named_child_count == 1):
            if OWN_FIELD.match(text(n)):
                return [(n, True)]
            for c in n.named_children[1:]:
                if t in INDEXED:
                    self.visit(c)
            base = self.base(n)
            return [(base, False)] if base is not None else []
        if t in ("assignment_pattern", "object_assignment_pattern", "default_parameter", "typed_default_parameter", "typed_parameter", "optional_parameter", "keyword_parameter", "simple_parameter", "parameter_declaration", "formal_parameter", "parameter", "required_parameter",
                 "variadic_parameter", "variadic_parameter_declaration", "property_promotion_parameter", "class_parameter"):
            value = fld(n, "value", "right", "default_value")
            if value is not None:
                self.visit(value)
            named = [*n.children_by_field_name("name"), *n.children_by_field_name("pattern"), *n.children_by_field_name("declarator"), *n.children_by_field_name("left")]
            if not named:
                named = [c for c in n.named_children if c.type in IDENT][:1] or [c for c in n.named_children if c != value and "type" not in c.type and c.type not in ("modifiers", "string_literal")][:1]
            return [x for c in named for x in self.targets(c)]
        if t == "pair_pattern":
            return self.targets(fld(n, "value"))
        if t in ("tuple_struct_pattern", "struct_pattern", "class_pattern", "scoped_identifier", "field_pattern", "keyword_pattern"):
            head = fld(n, "type") or (n.named_children[0] if n.named_children and t in ("class_pattern", "keyword_pattern") else None)
            if t == "field_pattern":
                inner = fld(n, "pattern")
                return self.targets(inner) if inner is not None else [x for c in n.named_children for x in self.targets(c)]
            return [] if t == "scoped_identifier" else [x for c in n.named_children if c != head for x in self.targets(c)]
        if t == "dotted_name":
            return [(n.named_children[0], True)] if n.named_child_count == 1 else []
        if t in ("function_declarator", "array_declarator", "pointer_declarator", "reference_declarator", "parenthesized_declarator", "init_declarator"):
            inner = fld(n, "declarator") or (n.named_children[0] if n.named_children else None)
            return self.targets(inner)
        if t in COMMENT or "literal" in t and t != "list_literal" or "type" in t and "pattern" not in t or t in ("integer", "string", "modifiers", "match_guard"):
            return []
        skip = fld(n, "type")
        return [x for c in n.named_children if c != skip for x in self.targets(c)]

    def base(self, n: Node) -> Node | None:
        while n is not None and n.type not in IDENT:
            if OWN_FIELD.match(text(n)):
                return n
            nxt = fld(n, "object", "value", "operand", "argument", "expression", "array", "scope", "table") if n.type != "call" else None
            if nxt is None and n.named_children and n.type in MEMBER | INDEXED | {"parenthesized_expression", "variable_list", "unary_expression", "prefix_expression"}:
                nxt = n.named_children[0]
            if nxt is None:
                return None
            n = nxt
        return n

    def sources(self, n: Node | None) -> list[str]:
        """Variables an expression reads, or the functions it calls when it reads none."""
        names: dict[str, None] = {}
        calls: dict[str, None] = {}
        stack = [n] if n is not None else []
        while stack:
            c = stack.pop()
            if c.type in FUNCTIONS or c.type in COMMENT:
                continue
            raw = text(c) if c.child_count < 6 and c.end_byte - c.start_byte < 80 else ""
            if c.type in CALLS:
                callee = fld(c, "function", "method", "name", "constructor", "type") or (c.named_children[0] if c.named_children else None)
                calls.setdefault(squash(text(callee), 40) + "()")
                if callee is not None and callee.type in MEMBER and (b := self.base(callee)) is not None:
                    names.setdefault(self.name_of(b))
                stack.extend(reversed([k for k in c.named_children if k != callee]))
                continue
            if c.type in IDENT or OWN_FIELD.match(raw):
                if raw not in ("self", "this", "$this") and not (self.lang == "rust" and raw[:1].isupper()):
                    names.setdefault(raw)
                continue
            skip = [c.child_by_field_name(f) for f in SKIP_FIELDS] + ([c.child_by_field_name("name")] if c.type in MEMBER | {"keyword_argument"} else [])
            stack.extend(reversed([k for k in c.named_children if k not in skip and k.type != "navigation_suffix"]))
        return list(names)[:8] or list(calls)[:4]

    # -- walking -----------------------------------------------------------------------
    def parameters(self, fn: Node) -> None:
        when = fn.start_byte
        box = fld(fn, "parameters", "parameter")
        if box is None:
            d = fld(fn, "declarator")
            while d is not None and box is None:
                box = fld(d, "parameters")
                d = fld(d, "declarator")
        if box is None:
            box = next((c for c in fn.named_children if c.type in ("function_value_parameters", "lambda_parameters", "formal_parameter_list")), None)
        recv = fld(fn, "receiver")
        for part in [recv, box]:
            at = 0
            for c in ([part] if part.type in IDENT else part.named_children) if part is not None else []:
                if c.type in COMMENT or c.type in ("self_parameter", "string_literal"):
                    continue
                named = [n for n, new in self.targets(c) if new]
                for n in named:
                    self.define(n, "parameter", when, [], fn, part=taken(n))
                    if fn is self.fn.node and part is box and not (self.lang == "python" and at == 0 and self.name_of(n) in ("self", "cls")):
                        self.params.append(self.name_of(n))
                        self.slots[self.name_of(n)] = (at, taken(n))
                if not (self.lang == "python" and at == 0 and [self.name_of(n) for n in named] in (["self"], ["cls"])):
                    at += len(named) if self.lang == "go" else 1
        result = fld(fn, "result")
        if result is not None and self.lang == "go":
            for c in result.named_children:
                for n in c.children_by_field_name("name"):
                    self.define(n, "assignment", when, [], fn)

    def visit(self, n: Node | None) -> None:
        if n is None:
            return None
        t = n.type
        if t in COMMENT or not n.is_named and not n.child_count:
            return
        if t in FUNCTIONS and n is not self.fn.node or self.lang == "ruby" and t in ("do_block", "block"):
            return self.function(n)
        if t in IDENT:
            if not self.is_label(n):
                self.use(n)
            return None
        if t in MEMBER and OWN_FIELD.match(text(n)):
            p = n.parent
            if not (p is not None and p.type in CALLS and fld(p, "function") == n):
                self.use(n)
            return None
        if t in ("import_statement", "import_from_statement"):
            for c in [*n.children_by_field_name("name")]:
                local = fld(c, "alias") or (c.named_children[0] if c.type == "dotted_name" and c.named_children else c)
                self.define(local, "import", n.end_byte, [squash(text(fld(n, "module_name")) or text(c), 60)])
            return None
        if t in ("global_statement", "nonlocal_statement", "global_declaration"):
            for c in n.named_children:
                self.free.add(self.name_of(c))
            return None
        if self.lang == "lua" and t == "variable_declaration" and not any(c.type == "assignment_statement" for c in n.named_children):
            for x, _ in self.targets(n.named_children[0] if n.named_children else None):
                self.define(x, "assignment", n.end_byte, [], self.scope_of(n))
            return None
        if self.lang == "scala" and t == "infix_expression" and re.fullmatch(r"[^=<>!]{1,2}=", text(fld(n, "operator"))):
            return self.assignment(n)
        if t in ASSIGNS or t in DECLARES or t == "named_expression":
            return self.assignment(n)
        if t == "declaration" and self.lang in ("c", "cpp"):
            for c in n.children_by_field_name("declarator"):
                if c.type == "init_declarator":
                    self.visit(c)
                elif c.type != "function_declarator":
                    for x, _ in self.targets(c):
                        self.define(x, "assignment", n.end_byte, [], self.scope_of(n))
            return None
        if t in BUMPS and re.search(r"\+\+|--", text(n)):
            for x, new in self.targets(n.named_children[0]):
                self.use(x)
                self.define(x, "update", n.end_byte, [self.name_of(x)], weak=not new, part="" if new else written(n.named_children[0]))
            return None
        if t in ("class_definition", "class_declaration") and n is not self.fn.node and (named := fld(n, "name")) is not None and named.type in IDENT:
            self.define(named, "assignment", n.start_byte, [], None if self.lang in FUNCTION_SCOPED else self.scope_of(n))
        if t in LOOPS and self.each(n):
            return None
        if self.lang == "ruby" and t == "call" and (blk := fld(n, "block")) is not None and text(fld(n, "method")) in BLOCK_LOOPS:
            return self.block_loop(n, blk)
        if t in COMPREHENSION:
            for clause in (c for c in n.named_children if c.type == "for_in_clause"):
                self.visit(fld(clause, "right"))
                for x, _ in self.targets(fld(clause, "left")):
                    self.declare(x, self.name_of(x), n, n.start_byte)
            for c in n.named_children:
                if c.type != "for_in_clause":
                    self.visit(c)
            return None
        if t == "as_pattern":
            self.visit(n.named_children[0])
            for x, _ in self.targets(fld(n, "alias")):
                self.define(x, "assignment", n.end_byte, self.sources(n.named_children[0]), value=n.named_children[0])
            return None
        if t in ("exception_variable", "catch_declaration", "catch_formal_parameter") or t in CATCH:
            return self.caught(n)
        if t in ("case_pattern", "let_condition", "match_pattern", "declaration_pattern", "declaration_expression", "type_pattern", "in_clause", "var_pattern", "record_pattern_component") or t.endswith("_switch_statement") and fld(n, "alias") is not None:
            return self.pattern(n)
        if t in CALLS:
            self.changed_by_call(n)
        skip = [n.child_by_field_name(f) for f in SKIP_FIELDS if not (f == "type" and t in NEW)]
        for c in n.children:
            if c.is_named and c not in skip:
                self.visit(c)
        return None

    def is_label(self, n: Node) -> bool:
        p = n.parent
        if p is None:
            return False
        t = p.type
        if t in ("method_invocation", "member_access_expression", "keyword_argument", "named_argument", "scoped_call_expression", "member_call_expression", "nullsafe_member_call_expression", "class_constant_access_expression", "name_colon", "argument"):
            return p.child_by_field_name("name") == n
        if t in ("jsx_opening_element", "jsx_closing_element", "jsx_self_closing_element"):
            return p.child_by_field_name("name") == n
        if t == "call" and self.lang == "ruby":
            return p.child_by_field_name("method") == n
        if t in ("navigation_suffix", "dotted_name", "scoped_identifier", "generic_name", "type_argument_list", "qualified_name", "label", "marker_annotation", "annotation", "import_specifier"):
            return True
        if t == "value_argument":
            return p.named_children[0] == n and any(c.type == "=" for c in p.children)
        if t == "literal_element" and p.parent is not None and p.parent.type == "keyed_element":
            return p.parent.named_children[0] == p
        if t == "token_tree":
            nxt = n.next_sibling
            return nxt is not None and nxt.type in ("!", "::") or n.prev_sibling is not None and n.prev_sibling.type in (".", "::")
        return False

    def function(self, n: Node) -> None:
        """A nested function runs later, or never, so what it does to outer variables is inferred."""
        named = fld(n, "name")
        if named is not None and n.type not in LAMBDA and named.type in IDENT:
            self.define(named, "assignment", n.start_byte, [], None if self.lang in FUNCTION_SCOPED else self.scope_of(n))
        outer, owner = self.nested, self.owner
        self.nested, self.owner = outer or (n.start_byte, n.end_byte), n
        self.parameters(n)
        body = _body(n)
        if body is not None:
            self.visit(body)
        self.nested, self.owner = outer, owner

    def assignment(self, n: Node) -> None:
        t = n.type
        op = next((c.type for c in n.children if not c.is_named and re.fullmatch(r"[^\w\s]*=", c.type)), "=") if t not in AUG else "+="
        if (o := fld(n, "operator")) is not None:
            op = text(o)
        compound = op not in ("=", ":=")
        lefts = [*n.children_by_field_name("left"), *n.children_by_field_name("name"), *n.children_by_field_name("pattern"), *n.children_by_field_name("declarator")]
        right = fld(n, "right", "value")
        if self.lang == "kotlin":
            lefts = [c for c in n.named_children if c.type in ("variable_declaration", "multi_variable_declaration", "directly_assignable_expression")]
            after = [c for c in n.named_children if lefts and c.start_byte > lefts[-1].end_byte and "type" not in c.type]
            right = after[-1] if after else None
        elif self.lang == "lua" and n.named_child_count == 2:
            lefts, right = [n.named_children[0]], n.named_children[1]
        elif self.lang == "csharp" and t == "variable_declarator":
            right = next((c for c in reversed(n.named_children) if c not in lefts), None)
        if self.lang == "python" and t == "assignment" and right is None:
            return  # an annotation without a value
        if right is not None:
            self.visit(right)
        if self.lang == "csharp" and n.parent is not None and n.parent.type == "initializer_expression":
            return  # new User { Name = name } names a field, not a variable
        if (alt := fld(n, "alternative")) is not None:
            self.visit(alt)
        scope = None
        if self.lang == "lua" and n.parent is not None and n.parent.type == "variable_declaration":
            scope = self.scope_of(n.parent)
        if t in DECLARES:
            scope = self.scope_of(n)
            if self.lang in JS and n.parent is not None and n.parent.type == "variable_declaration":
                scope = self.owner
        origin = self.sources(right)
        copy = ""
        if right is not None and (m := re.fullmatch(r"(&\s*(?:mut\s+)?)?([$@]?\w+(?:(?:\.|->)\w+)?)", text(right))) and (m[1] or self.lang in SHARED) and (right.type in IDENT or m[1] or OWN_FIELD.match(m[2])):
            copy = m[2]
        effective = min(n.end_byte, right.end_byte if right is not None else n.end_byte)
        pairs = together(lefts, right)
        for left in lefts:
            for x, new in self.targets(left):
                value = next((v for a, v in pairs if a.start_byte <= x.start_byte < a.end_byte), right)
                spot = next((c for c in left.named_children if c.start_byte <= x.start_byte < c.end_byte), left) if left.type in LISTS else left
                part = (written(spot) if spot.type in MEMBER | INDEXED | {"directly_assignable_expression"} else "") if not new else "" if value is not right else taken(x)
                if compound or not new:
                    self.events.append(Event(self.name_of(x), x.start_byte, x.start_byte, first_line(x), "use", "update", nested=self.nested, node=x))
                self.define(x, "update" if compound or not new else "assignment", effective, ([self.name_of(x)] if compound and self.name_of(x) not in origin else []) + origin, scope, copy=copy if new and not compound else "", weak=not new, value=value, part=part)

    def each(self, n: Node) -> bool:
        """Loops that hand out one element after another."""
        t, item, coll = n.type, None, None
        clause = next((c for c in n.named_children if c.type == "range_clause"), None)
        if clause is not None:
            item, coll = fld(clause, "left"), fld(clause, "right")
        elif self.lang == "lua" and t == "for_statement":
            clause = fld(n, "clause")
            if clause is None or clause.named_child_count < 2:
                return False
            item, coll = clause.named_children[0], clause.named_children[-1] if clause.type == "for_generic_clause" else clause
            if coll is clause:  # for i = 1, 3
                for c in clause.named_children[1:]:
                    self.visit(c)
                self.define(item, "loop", clause.end_byte, self.sources(clause.named_children[1]), n, value=clause.named_children[1])
                self.visit(fld(n, "body"))
                return True
        elif self.lang == "scala" and t == "for_expression":
            for e in (c for c in (fld(n, "enumerators") or n).named_children if c.type == "enumerator"):
                parts = e.named_children
                if len(parts) > 1:
                    self.visit(parts[1])
                    for x, _ in self.targets(parts[0]):
                        self.define(x, "loop", parts[1].end_byte, self.sources(parts[1]), n, value=parts[1])
                for c in parts[2:]:
                    self.visit(c)
            self.visit(fld(n, "body"))
            return True
        elif t in ("for_in_statement", "enhanced_for_statement", "for_range_loop", "for_expression", "for") or t == "foreach_statement" and self.lang == "csharp" or t == "for_statement" and self.lang == "python":
            item, coll = fld(n, "left", "name", "pattern", "declarator"), fld(n, "right", "value")
        elif t == "foreach_statement":
            named = [c for c in n.named_children if c.type not in COMMENT and c != fld(n, "body")]
            coll, item = (named[0], named[1]) if len(named) > 1 else (None, None)
        elif t == "for_statement" and self.lang == "kotlin":
            item = next((c for c in n.named_children if c.type in ("variable_declaration", "multi_variable_declaration")), None)
            coll = next((c for c in n.named_children if item is not None and c.start_byte > item.end_byte), None)
        if coll is None:
            return False
        self.visit(coll)
        origin = self.sources(coll)
        local = self.lang not in FUNCTION_SCOPED and (self.lang not in JS or fld(n, "kind") is not None) and not (self.lang == "go" and ":=" not in text(clause))
        for x, new in self.targets(item):
            self.define(x, "loop", coll.end_byte, origin, n if local else None, weak=not new, value=coll)
        for c in n.named_children:
            if c not in (item, coll, clause) and c != fld(n, "type"):
                self.visit(c)
        return True

    def block_loop(self, n: Node, blk: Node) -> None:
        recv = fld(n, "receiver")
        for c in (recv, fld(n, "arguments")):
            if c is not None:
                self.visit(c)
        params = fld(blk, "parameters")
        for x, _ in self.targets(params):
            self.declare(x, self.name_of(x), blk, blk.start_byte)
            self.events.append(Event(self.name_of(x), x.start_byte, x.end_byte, first_line(x), "define", "loop", self.sources(recv), nested=self.nested, node=x, value=recv))
        if (body := fld(blk, "body")) is not None:
            self.visit(body)

    def caught(self, n: Node) -> None:
        if n.type in CATCH:
            inner = fld(n, "body") or next((k for k in reversed(n.named_children) if k.type in FLAT), None)
            names = [fld(n, "name")] if self.lang == "php" else [fld(n, "parameter")] if self.lang in JS else [c for c in n.named_children if c.type == "simple_identifier"][:1] if self.lang == "kotlin" else []
            for c in names:
                for x, _ in self.targets(c):
                    self.define(x, "assignment", x.end_byte, [], None if self.lang in FUNCTION_SCOPED else n)
            for c in n.named_children:
                if c not in names and c != inner:
                    if self.lang == "cpp" and c.type == "parameter_list":
                        for x, _ in [y for p in c.named_children for y in self.targets(p)]:
                            self.define(x, "assignment", x.end_byte, [], n)
                    elif self.lang not in ("kotlin", "php"):
                        self.visit(c)
            if inner is not None:
                self.visit(inner)
            return
        named = fld(n, "name") or (n.named_children[0] if n.type == "exception_variable" else None)
        if named is not None:
            for x, _ in self.targets(named):
                self.define(x, "assignment", x.end_byte, [], None if self.lang in FUNCTION_SCOPED else self.scope_of(n))

    def pattern(self, n: Node) -> None:
        t = n.type
        if t.endswith("_switch_statement"):
            value = fld(n, "value")
            self.visit(value)
            for x, _ in self.targets(fld(n, "alias")):
                self.define(x, "assignment", value.end_byte, self.sources(value), n, value=value)
            for c in n.named_children:
                if c.type in CASES:
                    self.visit(c)
            return
        value, guard = fld(n, "value"), fld(n, "condition")
        if value is not None:
            self.visit(value)
        if t == "case_pattern":
            stack, found = [n], []
            while stack:  # a single bare name captures; a dotted name is compared
                c = stack.pop()
                if c.type == "dotted_name":
                    if c.named_child_count == 1 and (c.parent is None or c.parent.type != "class_pattern"):
                        found.append((c.named_children[0], True))
                    continue
                stack.extend(c.named_children)
        elif t in ("declaration_pattern", "declaration_expression", "var_pattern"):
            found = self.targets(fld(n, "name"))
        elif t in ("type_pattern", "record_pattern_component"):
            found = [(c, True) for c in n.named_children if c.type == "identifier"]
        elif t == "let_condition":
            found = self.targets(fld(n, "pattern"))
        else:
            found = [x for c in n.named_children if c not in (guard, value, fld(n, "body")) for x in self.targets(c)]
        for x, _ in found:
            scope = None if self.lang in FUNCTION_SCOPED else n if t == "let_condition" else self.scope_of(n)
            self.define(x, "assignment", value.end_byte if value is not None else x.end_byte, self.sources(value), scope, value=value)
        for c in (guard, fld(n, "body") if t == "in_clause" else None):
            if c is not None:
                self.visit(c)

    def changed_by_call(self, n: Node) -> None:
        callee = fld(n, "function", "method", "name") or (n.named_children[0] if n.named_children else None)
        if callee is None:
            return
        obj = fld(n, "object", "receiver")
        name = re.split(r"\.|::|->|\?\.", text(callee))[-1]
        if obj is None and callee.type in MEMBER:
            obj = fld(callee, "object", "value", "operand", "expression", "argument") or callee.named_children[0]
        if obj is not None and MUTATORS.match(name) and (b := self.base(obj)) is not None and text(b) not in ("self", "this", "$this"):
            self.define(b, "update", n.end_byte, self.sources(fld(n, "arguments")), weak=True, sure=False, value=fld(n, "arguments"))
        args = fld(n, "arguments")
        for a in args.named_children if args is not None else []:
            raw = text(a)
            if self.lang in ("c", "cpp", "go") and raw.startswith("&") or self.lang == "rust" and raw.startswith("&mut ") or self.lang == "csharp" and re.match(r"(ref|out)\s+\w+$", raw):
                b = self.base(a if a.type not in ("argument",) else a.named_children[-1])
                if b is not None:
                    self.define(b, "update", n.end_byte, [f"{squash(name, 40)}()"], weak=True, sure=False)


def key_text(n: Node | None) -> str:
    """The name of a field, a literal key or a literal position. Empty when it is worked out at run time."""
    if n is None:
        return ""
    raw = text(n).strip()
    if n.type == "literal_element" and n.named_child_count == 1:
        n = n.named_children[0]
    if re.fullmatch(r"\d+", raw):
        return f"#{raw}"
    if m := re.fullmatch(r"[:\"']?([\w$-]+)[\"':]?", raw):
        return m[1] if raw[0] in "\"':" or raw[-1] == ":" or "identifier" in n.type or n.type in ("name", "string") else ""
    return ""


def written(left: Node) -> str:
    """``x`` for ``obj.x = ...`` and for ``obj["x"] = ...``. Empty for a deeper place or a key known only at run time."""
    if left.type == "directly_assignable_expression" and left.named_child_count == 1:
        left = left.named_children[0]
    kids = left.named_children
    if left.type in INDEXED and kids and kids[0].type in MEMBER and kids[0].named_children and kids[0].named_children[0].type in IDENT:
        return written(kids[0])  # obj.items[3] = x changes the field items
    if len(kids) < 2 or kids[0].type not in IDENT:
        return ""
    last = kids[-1]
    while last.type in ("navigation_suffix", "indexing_suffix", "value_arguments", "value_argument", "bracketed_argument_list", "argument") and last.named_child_count == 1:
        last = last.named_children[0]
    return key_text(last) if left.type in MEMBER or "identifier" not in last.type and last.type != "variable_name" else ""


def taken(x: Node) -> str:
    """The part of a value that a name in a destructuring pattern receives: a field, or ``#0`` for the first element."""
    if x.type == "shorthand_property_identifier_pattern":
        return text(x)
    p = x.parent
    if p is None:
        return ""
    if p.type == "pair_pattern":
        return key_text(fld(p, "key"))
    if p.type in ("pattern_list", "tuple_pattern", "array_pattern", "left_assignment_list", "multi_variable_declaration", "expression_list") and not any("splat" in c.type or "rest" in c.type for c in p.named_children):
        return f"#{p.named_children.index(x)}"
    if p.type == "variable_declaration" and p.parent is not None and p.parent.type == "multi_variable_declaration":
        return f"#{p.parent.named_children.index(p)}"
    return ""


LISTS = {"expression_list", "pattern_list", "tuple_pattern", "tuple", "left_assignment_list", "right_assignment_list", "array", "array_pattern", "list", "list_pattern", "tuple_expression"}


def together(lefts: list[Node], right: Node | None) -> list[tuple[Node, Node]]:
    """``a, b = x, y`` gives (a, x) and (b, y)."""
    if right is None or right.type not in LISTS or len(lefts) != 1 or lefts[0].type not in LISTS:
        return []
    a, b = lefts[0].named_children, right.named_children
    if len(a) != len(b) or any("splat" in c.type or "rest" in c.type or "spread" in c.type for c in [*a, *b]):
        return []
    return list(zip(a, b, strict=True))


# ---- reaching definitions -------------------------------------------------------------------
def locator(b: Builder) -> Callable[[int], int]:
    """A function that gives the smallest step around a position, or -1."""
    spans = sorted((a, -z, i) for i, s in enumerate(b.steps) for a, z in s.spans)
    starts = [a for a, _, _ in spans]
    parent: list[int] = []
    stack: list[int] = []
    for k, (a, _, _) in enumerate(spans):
        while stack and -spans[stack[-1]][1] <= a:
            stack.pop()
        parent.append(stack[-1] if stack else -1)
        stack.append(k)

    def find(at: int) -> int:
        k = bisect_right(starts, at) - 1
        while k >= 0 and -spans[k][1] <= at:
            k = parent[k]
        return spans[k][2] if k >= 0 else -1

    return find


def _assign(b: Builder, events: list[Event], find: Callable[[int], int] | None = None) -> dict[int, list[Event]]:
    """Give each event to the smallest step that contains it."""
    find = find or locator(b)
    out: dict[int, list[Event]] = defaultdict(list)
    for e in events:
        if (i := find(e.at)) >= 0:
            out[i].append(e)
    for items in out.values():
        items.sort(key=lambda e: (e.when, e.action != "use"))
    return out


def _element(n: Node | None) -> bool:
    """Whether a name is written as in ``obj.items[3] = x``, which leaves the rest of the field as it was."""
    p = n.parent if n is not None else None
    return p is not None and p.type in MEMBER and p.parent is not None and p.parent.type in INDEXED


def _reaching(b: Builder, at: dict[int, list[Event]], first: list[Event], fields: bool = False) -> list[tuple[Event, Event]]:
    """(definition, use) pairs for one variable. ``first`` holds the values that exist before the function starts.

    With ``fields``, writing ``obj.x`` replaces an earlier write to ``obj.x`` and nothing else.
    """
    into: dict[int, set[int]] = defaultdict(set)
    defs: dict[int, Event] = {id(e): e for e in first}
    into[0] |= set(defs)
    nxt = defaultdict(list)
    for (a, c, kind), partial in b.edges.items():
        nxt[a].append((c, kind, partial))

    def replace(live: set[int], e: Event) -> None:
        if e.action == "define":
            live.clear()
        elif fields and e.part and e.sure and not _element(e.node):
            live -= {d for d in live if defs[d].action == "change" and defs[d].part == e.part}
        live.add(id(e))

    def through(i: int, stop: str = "") -> set[int]:
        live = set(into[i])
        for e in at.get(i, ()):
            if e.action == "use" or stop == "partial" and e.action == "define" or stop == "done" and e.kind == "loop":
                continue
            defs[id(e)] = e
            replace(live, e)
        return live

    work, seen = [0], set()
    while work:
        i = work.pop()
        seen.add(i)
        full, half, done = through(i), through(i, "partial"), through(i, "done")
        for c, kind, partial in nxt[i]:
            live = half if partial else done if kind == "done" else full
            if c != b.EXIT and (c not in seen or not live <= into[c]):
                into[c] |= live
                work.append(c)
    pairs = []
    for i in seen:
        live = set(into[i])
        for e in at.get(i, ()):
            if e.action == "use":
                pairs += [(defs[d], e) for d in live]
            else:
                replace(live, e)
    return pairs


def data_flow(language: str, source: bytes, line: int, name: str) -> dict:
    """Where one variable of a function gets its values, and where each value can arrive."""
    if language in CONTROL_ONLY:
        return {"supported": False, "reason": f"Control flow is worked out for {BY_ID[language].name}, but not yet where values go.", "name": name, "notes": [], "definitions": [], "uses": [], "links": [], "names": [], "function": None, "arguments": [], "parameter": None}
    empty = {"supported": False, "reason": "", "name": name, "notes": [], "definitions": [], "uses": [], "links": [], "names": [], "function": None, "arguments": [], "parameter": None}
    fn, reason, root = _locate(language, source, line)
    if fn is None or root is None:
        return empty | {"reason": reason}
    about = {"name": fn.name, "start": fn.start, "end": fn.end}
    b = _prepare(language, source, fn)
    if b is None:
        return empty | {"reason": "This function is too large or too deeply nested to analyse.", "function": about}
    found = Variables(language, fn)
    try:
        events = found.collect()
    except RecursionError:
        return empty | {"reason": "This function is too deeply nested to analyse.", "function": about}
    lines = source.decode("utf-8", "replace").splitlines()
    names = list(dict.fromkeys(e.name for e in sorted(events, key=lambda e: e.at) if e.action != "use" or OWN_FIELD.match(e.name) or e.name.startswith("@")))
    have = {e.name for e in events}
    want = next((x for x in (name, f"${name}", f"@{name}", f"self.{name}", f"this.{name}", f"$this->{name}") if x in have), None)
    if want is None:
        return empty | {"reason": f"“{name}” is not a variable of this function." if name else "Choose a variable.", "function": about, "names": names[:80]}
    mine = [e for e in events if e.name == want]
    here = [e for e in mine if e.line == line]
    keys = {e.key for e in mine}
    key = here[0].key if here else next((e.key for e in mine if e.action == "define"), mine[0].key)
    notes = []
    if len(keys) > 1:
        notes.append(f"The function has {len(keys)} separate variables called {want}. This is the one {'on' if here else 'defined first, on'} line {next(e.line for e in mine if e.key == key)}.")
    chosen = [e for e in events if e.key == key]
    chosen += _aliases(language, events, chosen, found, notes)
    outer = "#" not in key
    first = [_before(language, source, fn, want, notes)] if outer else []
    pairs = _reaching(b, _assign(b, chosen), first)
    if any(e.nested for e in chosen):
        notes.append("A function defined inside this one also uses it. When that runs is not visible here, so those links are inferred.")
    if any(e.action == "change" and not e.sure and not e.nested for e in chosen):
        notes.append("Some calls probably change the value in place, judging by their name or by a reference passed to them. Those links are inferred.")
    if fn.node.has_error:
        notes.append("The parser did not recognise part of this function, so entries may be missing.")

    def say(i: int) -> str:
        return squash(lines[i - 1], 160) if 0 < i <= len(lines) else ""

    defs: dict[tuple[int, str], dict] = {}
    linked = {id(d) for d, _ in pairs}
    for e in sorted([*[f for f in first if id(f) in linked or not any(c.action != "use" for c in chosen)], *(c for c in chosen if c.action != "use")], key=lambda e: (e.kind not in ("outer", "import") or not outer, e.line, e.when)):
        d = defs.setdefault((e.line, e.kind), {"line": e.line, "text": say(e.line), "kind": e.kind, "from": []})
        d["from"] += [x for x in e.origin if x not in d["from"]]
    uses: dict[tuple[int, str], dict] = {}
    for e in sorted((c for c in chosen if c.action == "use"), key=lambda e: e.at):
        uses.setdefault((e.line, e.kind), {"line": e.line, "text": say(e.line), "kind": e.kind})
    links: dict[tuple[int, int], str] = {}
    for d, u in sorted(pairs, key=lambda p: (p[0].line, p[1].line)):
        sure = "verified" if d.sure and u.sure else "inferred"
        if links.get((d.line, u.line)) != "verified":
            links[(d.line, u.line)] = sure
    reached = {u.line for _, u in pairs}
    missed = sorted({u["line"] for u in uses.values()} - reached)
    if missed:
        notes.append(f"No value was found that reaches line {', '.join(map(str, missed[:5]))}. The code there may never run.")
    return {"supported": True, "reason": "", "name": want, "notes": notes, "definitions": list(defs.values()), "uses": list(uses.values()), "links": [{"from": a, "to": z, "certainty": c} for (a, z), c in links.items()], "names": names[:80],
            "function": about, "arguments": [e.argument | {"use": e.line} for e in chosen if e.argument], "parameter": found.params.index(want) if want in found.params and any(e.kind == "parameter" for e in chosen) else None}


def _aliases(language: str, events: list[Event], chosen: list[Event], found: Variables, notes: list[str]) -> list[Event]:
    """Changes made through another name for the same object."""
    key = chosen[0].key
    others: dict[str, tuple[str, int]] = {}
    for e in events:
        if not e.copy or e.nested:
            continue
        source = found.resolve(e.copy, e.at)
        if source == key and e.key != key:
            others[e.key] = (e.name, e.line)
        elif e.key == key and source != key and language in SHARED:
            others[source] = (e.copy, e.line)
    out = []
    for e in events:
        if e.key in others and e.action == "change" and e.line >= others[e.key][1]:
            out.append(Event(chosen[0].name, e.at, e.when, e.line, "change", "update", [e.name], False, e.nested, key=key))
            notes.append(f"From line {others[e.key][1]}, {others[e.key][0]} can be the same object as {chosen[0].name}, so a change through it is counted here as inferred.")
    notes[:] = list(dict.fromkeys(notes))
    return out


def _before(language: str, source: bytes, fn: Function, name: str, notes: list[str]) -> Event:
    """The value a variable already has when the function starts."""
    at = fn.node.start_byte
    if OWN_FIELD.match(name) or name.startswith("@"):
        notes.append(f"{name} belongs to the object, so other functions can change it between calls.")
        return Event(name, at, at, fn.start, "define", "outer", sure=False)
    parsed = parse_source(language, source)
    for imp in parsed.imports:
        if name in imp.aliases or name in imp.names:
            return Event(name, at, at, imp.line, "define", "import", [imp.module])
    top = next((s for s in parsed.symbols if s.name == name and s.parent is None), None)
    if top is not None:
        return Event(name, at, at, top.name_line or top.start_line, "define", "outer")
    root, p = fn.node, fn.node.parent
    while p is not None:
        if p.type in FUNCTIONS and (body := _body(p)) is not None:
            around = Variables(language, Function(p, "", first_line(p), last_line(p), body)).collect()
            hit = next((e for e in reversed(around) if e.name == name and e.action == "define" and not e.nested), None)
            if hit:
                notes.append(f"{name} belongs to the function around this one.")
                return Event(name, at, at, hit.line, "define", "outer", hit.origin, sure=False)
        root, p = p, p.parent
    outside = Variables(language, Function(root, "", 1, last_line(root), root)).collect()
    hit = next((e for e in outside if e.name == name and e.action == "define" and not e.nested), None)
    if hit:
        return Event(name, at, at, hit.line, "define", "outer", hit.origin)
    notes.append(f"{name} is defined outside this function, and the place was not found in this file.")
    return Event(name, at, at, fn.start, "define", "outer", sure=False)


def arguments_at(language: str, source: bytes, line: int, names: set[str], index: int, parameter: str) -> list[str]:
    """What the calls on a line hand to one parameter, as written. Empty when the call relies on a default."""
    tree = parse_tree(language, source) if language in SUPPORTED else None
    if tree is None:
        return []
    out, stack = [], [tree.root_node]
    while stack:
        n = stack.pop()
        if not first_line(n) <= line <= last_line(n):
            continue
        if n.is_named and n.type in CALLS:
            callee = fld(n, "function", "method", "name", "constructor", "type") or (n.named_children[0] if n.named_children else None)
            name = re.split(r"\.|::|->|\?\.|\\\\", re.sub(r"<.*>|\(.*\)", "", text(callee), flags=re.S))[-1].strip()
            args = fld(n, "arguments") or next((c for c in n.named_children if c.type in ARGUMENTS), None)
            if args is None and (suffix := next((c for c in n.named_children if c.type == "call_suffix"), None)) is not None:
                args = next((c for c in suffix.named_children if c.type in ARGUMENTS), None)
            if name in names and args is not None and (callee.end_point[0] + 1 == line if callee is not None else True):
                items = [a for a in args.named_children if a.type not in COMMENT]
                keyed = {text(fld(a, "name")).rstrip(":"): a for a in items if a.type in ("keyword_argument", "named_argument", "argument") and fld(a, "name") is not None}
                if parameter in keyed:
                    out.append(squash(text(fld(keyed[parameter], "value") or keyed[parameter].named_children[-1])))
                elif index < len(items) and items[index] not in keyed.values():
                    out.append(squash(text(items[index])))
        stack.extend(reversed(n.children))
    return out


__all__ = ["SUPPORTED", "arguments_at", "control_flow", "data_flow", "find_function"]

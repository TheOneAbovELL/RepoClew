"""Deterministic explanations read from the syntax tree.

This is not a language model. It describes what the syntax does in plain words, at
five levels, and never states anything that is not visible in the source.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from tree_sitter import Node

from . import components, explain_more, markup, naming
from .concepts import CONCEPTS
from .languages import BY_ID
from .model import FUNCTION_KINDS, Symbol
from .naming import words
from .parsing import MAX_DEPTH, _clean_comment, children_of, parse_source, parse_tree, symbols_between, text
from .remarks import LOOSE, SLOW, Remarks
from .shapes import (
    ASSIGN,
    AUG,
    BODY,
    CALL,
    CASE,
    CATCH,
    CLASS,
    COMMENT,
    COND,
    ELIF,
    ELSE,
    FINALLY,
    FUNC,
    IMPORT,
    JUMP,
    LEVELS,
    LOOP,
    NEW,
    RETURN,
    SKIP_READS,
    SWITCH,
    THROW,
    THROWS,
    TRY,
    UPDATE,
    WITH,
    WRAP,
    code,
    first_line,
    fld,
    join,
    last_line,
    sentence,
)

_ONE_RESULT = {"total", "count", "product", "combined"}
_RUNNING = {"total": "{0} holds the overall total", "count": "{0} says how many times that happened", "product": "{0} holds everything multiplied together", "combined": "{0} holds the combined result",
            "remainder": "{0} holds what is left after taking something off each time", "tally": "{0} holds a separate amount for each of its entries, not one total"}
_FOLDS = {"total": "adding to {0} on each pass", "count": "counting in {0}", "product": "multiplying into {0}", "combined": "folding each element into {0}", "remainder": "subtracting from {0} on each pass", "tally": "keeping a separate tally per entry of {0}"}
MAX_NEST, MAX_FACT_NODES, MAX_PHRASE = 40, 30_000, 20_000  # levels of blocks, nodes read for facts, bytes of one expression put into words
MAX_ROW = 1500  # characters about one line of code
TOOL_NOTE = re.compile(r"\s*(type:\s*ignore|noqa|pragma\b|pylint|mypy|ruff|fmt:|isort|nolint|go:\w|\+build|eslint|prettier|ts-(ignore|expect|nocheck)|@ts-|istanbul|c8 ignore|v8 ignore|coding[:=]|shellcheck|rubocop|checkstyle|noinspection|-\*-|!/|<reference|clang-format|NOLINT|phpcs|phpstan|@formatter|rustfmt|cspell|codespell)", re.I)
NUMBER = re.compile(r"^-?[\d_]+(\.\d+)?[a-zA-Z]*$")
OPS = {"+": "plus", "-": "minus", "*": "multiplied by", "/": "divided by", "%": "with the remainder after dividing by", "**": "to the power of",
       "//": "divided (rounded down) by", "==": "is equal to", "===": "is exactly equal to", "!=": "is not equal to", "!==": "is not exactly equal to",
       "<": "is less than", ">": "is greater than", "<=": "is at most", ">=": "is at least", "in": "is in", "not in": "is not in", "is": "is",
       "is not": "is not", "&&": "and", "||": "or", "and": "and", "or": "or", "??": "or, if that is missing,", "~=": "is not equal to",
       "-gt": "is greater than", "-lt": "is less than", "-eq": "is equal to", "-ne": "is not equal to", "-ge": "is at least", "-le": "is at most",
       "=~": "matches", "instanceof": "is a kind of", "..": "up to"}
AUG_WORDS = {"+=": ("Add", "to"), "-=": ("Subtract", "from"), "*=": ("Multiply", "by"), "/=": ("Divide", "by"), "||=": ("Fill in", "if empty with"), "??=": ("Fill in", "if empty with")}

_LOOSE = {"python", "javascript", "jsx", "typescript", "tsx", "php"}  # any value can be asked whether it is "true"
_NOT = {"not_operator", "unary_expression", "prefix_expression", "unary_op_expression", "unary", "prefix_unary_expression"}
_NAMES = {"identifier", "simple_identifier", "variable_name", "attribute", "member_expression", "selector_expression", "field_expression", "field_access", "member_access_expression", "navigation_expression", "instance_variable", "name"}
_BINARY = {"binary_operator", "binary_expression", "comparison_operator", "boolean_operator", "binary", "infix_expression", "comparison_expression", "conjunction_expression", "disjunction_expression", "logical_expression", "equality_expression",
           "logical_and_expression", "logical_or_expression", "relational_expression"}
_NEGATED = {"==": "is not equal to", "===": "is not equal to", "!=": "is equal to", "!==": "is equal to", "<": "is at least", ">": "is at most", "<=": "is greater than", ">=": "is less than", "in": "is not in", "not in": "is in", "is": "is not", "is not": "is",
            "instanceof": "is not a kind of", "=~": "does not match"}
_ASKS = {"startswith": ("{r} begins with {a}", "{r} does not begin with {a}"), "endswith": ("{r} ends with {a}", "{r} does not end with {a}"), "includes": ("{r} contains {a}", "{r} does not contain {a}"), "contains": ("{r} contains {a}", "{r} does not contain {a}"),
         "isEmpty": ("{r} is empty", "{r} is not empty"), "is_empty": ("{r} is empty", "{r} is not empty"), "empty?": ("{r} is empty", "{r} is not empty"), "nil?": ("{r} is missing", "{r} is present"), "is_none": ("{r} is missing", "{r} has a value"),
         "is_some": ("{r} has a value", "{r} is missing"), "is_err": ("{r} is an error", "{r} is not an error"), "is_ok": ("{r} succeeded", "{r} failed"), "isPresent": ("{r} has a value", "{r} is missing"), "present?": ("{r} is filled in", "{r} is empty or missing"),
         "blank?": ("{r} is empty or missing", "{r} is filled in"), "containsKey": ("{r} has an entry for {a}", "{r} has no entry for {a}")}
_ASKS |= {"startsWith": _ASKS["startswith"], "endsWith": _ASKS["endswith"], "starts_with": _ASKS["startswith"], "ends_with": _ASKS["endswith"], "include?": _ASKS["includes"], "contains_key": _ASKS["containsKey"], "has_key?": _ASKS["containsKey"], "key?": _ASKS["containsKey"]}
_PY = {"len": "the number of items in {0}", "sum": "the total of {0}", "str": "{0} turned into text", "int": "{0} turned into a whole number", "float": "{0} turned into a number", "sorted": "{0} in sorted order", "range": "the numbers from 0 up to, but not including, {0}",
       "round": "{0} rounded", "abs": "the size of {0}, ignoring its sign", "max": "the largest of {0}", "min": "the smallest of {0}", "enumerate": "each item of {0} together with its position", "reversed": "{0} in reverse order", "list": "a list of everything in {0}",
       "set": "the different items of {0}, without repeats", "tuple": "a fixed list of everything in {0}", "type": "the kind of thing that {0} is", "any": "whether at least one of {0} is true", "all": "whether every one of {0} is true", "bool": "whether {0} is true or not empty",
       "next": "the next item of {0}", "repr": "{0} as text for developers", "id": "the number that identifies {0} in memory", "json.dumps": "{0} turned into JSON text", "json.loads": "the data read from the JSON text {0}", "copy.copy": "a copy of {0}",
       "copy.deepcopy": "a full copy of {0}, including everything inside it", "os.path.exists": "whether {0} exists on disk", "os.path.basename": "the last part of the path {0}", "os.path.dirname": "the folder part of the path {0}", "os.path.abspath": "the full path of {0}"}
_JS = {"Object.keys": "the names of all entries in {0}", "Object.values": "the values of all entries in {0}", "Object.entries": "all names and values in {0}, in pairs", "JSON.stringify": "{0} turned into JSON text", "JSON.parse": "the data read from the JSON text {0}",
       "Array.isArray": "whether {0} is a list", "Number": "{0} turned into a number", "String": "{0} turned into text", "Boolean": "whether {0} is true or not empty", "parseInt": "{0} turned into a whole number", "parseFloat": "{0} turned into a number", "Array.from": "a list made from {0}",
       "Promise.all": "the answers of all jobs in {0}, once every one has finished", "Math.round": "{0} rounded", "Math.floor": "{0} rounded down", "Math.ceil": "{0} rounded up", "Math.abs": "the size of {0}, ignoring its sign", "encodeURIComponent": "{0} made safe to use in a web address"}
_GO = {"len": "the number of items in {0}", "string": "{0} turned into text", "strings.ToLower": "{0} in small letters", "strings.ToUpper": "{0} in capital letters", "strings.TrimSpace": "{0} without spaces around it", "errors.New": "a new error with the message {0}", "strconv.Itoa": "{0} turned into text"}
_KNOWN = {"python": _PY, "javascript": _JS, "jsx": _JS, "typescript": _JS, "tsx": _JS, "go": _GO}
_PAIRS = {"python": {"getattr": "the {1} attribute of {0}", "isinstance": "whether {0} is a kind of {1}", "hasattr": "whether {0} has the attribute {1}", "zip": "the items of {0} and {1} in pairs", "range": "the numbers from {0} up to, but not including, {1}",
                     "map": "each item of {1} changed by {0}", "filter": "only the items of {1} that pass {0}", "max": "the larger of {0} and {1}", "min": "the smaller of {0} and {1}", "os.path.join": "the path made from {0} and {1}", "divmod": "the result and the remainder of dividing {0} by {1}"},
          "go": {"append": "{0} with {1} added at the end", "strings.HasPrefix": "whether {0} begins with {1}", "strings.HasSuffix": "whether {0} ends with {1}", "strings.Contains": "whether {0} contains {1}", "strings.Split": "{0} cut into pieces at every {1}", "strings.Join": "the pieces of {0} joined with {1} between them",
                 "errors.Is": "whether the error {0} is, or was caused by, {1}"}}
_PAIRS |= dict.fromkeys(("javascript", "jsx", "typescript", "tsx"), {"Math.max": "the larger of {0} and {1}", "Math.min": "the smaller of {0} and {1}", "Object.assign": "{0} with everything from {1} copied into it"})
_JS_GAP, _DOLLAR = (r"`", r"\$\{([^{}]+)\}"), (r"[^']", r"\$\{?([A-Za-z_][\w.]*)")
_GAPS = {"python": (r"(?i)(f|rf|fr)[\"']", r"(?<!\{)\{([^{}:!]+)"), "javascript": _JS_GAP, "jsx": _JS_GAP, "typescript": _JS_GAP, "tsx": _JS_GAP, "ruby": (r"[^']", r"#\{([^{}]+)\}"), "kotlin": _DOLLAR, "dart": (r".", r"\$\{?([A-Za-z_][\w.]*)"), "php": _DOLLAR,
         "bash": _DOLLAR, "powershell": _DOLLAR, "scala": (r"[sf]\"", r"\$\{?([A-Za-z_][\w.]*)"), "csharp": (r"@?\$", r"(?<!\{)\{([^{}:]+)"), "swift": (r".", r"\\\(([^()]+)\)")}
_LAMBDAS = {"arrow_function", "function_expression", "generator_function", "lambda", "lambda_expression", "lambda_literal", "func_literal", "closure_expression", "anonymous_function", "function"}
_IDEAS = {  # kinds of syntax that name an idea of their own
    "slice": "slice", "slice_expression": "slice", "conditional_expression": "ternary", "ternary_expression": "ternary", "object_pattern": "destructuring", "array_pattern": "destructuring", "optional_chain": "optional_chaining",
    "conditional_access_expression": "optional_chaining", "spread_element": "spread", "rest_pattern": "spread", "list_splat": "spread", "dictionary_splat": "spread", "list_splat_pattern": "spread", "dictionary_splat_pattern": "spread", "yield": "generator",
    "yield_expression": "generator", "yield_statement": "generator", "await": "async", "await_expression": "async", "go_statement": "goroutine", "send_statement": "channel", "channel_type": "channel", "select_statement": "channel", "defer_statement": "defer",
    "reference_expression": "ownership", "reference_type": "ownership", "pointer_expression": "pointer", "pointer_declarator": "pointer", "type_arguments": "generic", "type_parameters": "generic", "generic_type": "generic", "type_argument_list": "generic",
    "template_argument_list": "generic", "regex": "regex", "regex_literal": "regex", "macro_invocation": "macro", "named_expression": "walrus", "type_annotation": "type_hint", "typed_parameter": "type_hint", "synchronized_statement": "lock", "lock_statement": "lock",
    "enum_declaration": "enum", "enum_item": "enum", "interface_declaration": "interface", "trait_item": "interface", "protocol_declaration": "interface", "interface_type": "interface", "this": "self", "list_comprehension": "comprehension",
    "dictionary_comprehension": "comprehension", "set_comprehension": "comprehension", "match_statement": "switch", "match_expression": "switch", "lambda": "lambda",
}


def _first_sentence(s: str) -> str:
    """Up to the first full stop that is not inside a piece of code."""
    for m in re.finditer(r"[.!?]\s+(?=[A-Z])", s):
        if s.count("`", 0, m.start()) % 2 == 0:
            return s[: m.start() + 1]
    return s


class Explainer(Remarks):
    def __init__(self, language: str, source: bytes, level: str = "beginner", purpose_of: Callable[[str], str] | None = None):
        self.language, self.src, self.level = language, source, level if level in LEVELS else "beginner"
        self.lines = source.decode("utf-8", "replace").splitlines()
        self.easy = self.level == "beginner"
        self.purpose_of = purpose_of or (lambda name: "")
        self.concepts: dict[str, None] = {}
        self.tree = None
        self.window = (1, len(self.lines) or 1)  # lines whose definitions may be needed
        self.too_deep = self.too_long = False
        self._setters: dict[str, str] | None = None
        self._last_kid: dict[int, int] = {}
        self.first: dict[str, int] = {}  # idea -> line where it first appears
        self._told: set[str] = set()
        self._plain: dict[int, str] | None = None
        self._nest = 0
        self._done: list[tuple[int, int, str]] = []  # (function, line, step) that leaves a trace outside
        self.given: set[str] = set()  # parameters of the function being explained
        self._symbols: list[Symbol] | None = None
        self._starting: dict[int, list[Symbol]] = {}

    def symbol_at(self, node: Node, functions: bool = True):
        """The indexed symbol that starts where this node starts."""
        symbols, a, b = self.symbols(), first_line(node), last_line(node)
        fits = lambda s: (s.kind in FUNCTION_KINDS) == functions and s.kind != "variable"  # noqa: E731
        if b - a > len(self._starting):
            return next((s for s in symbols if a <= s.start_line <= b and fits(s)), None)
        return next((s for ln in range(a, b + 1) for s in self._starting.get(ln, ()) if fits(s)), None)

    def symbol_after(self, node: Node) -> Symbol | None:
        """The definition that a comment above it describes."""
        self.window = min(self.window[0], first_line(node)), max(first_line(node), min(self.window[1], last_line(node)))
        self._symbols = None
        got = self.symbol_at(node) or self.symbol_at(node, functions=False)
        self._symbols, self.window = None, (1, len(self.lines) or 1)
        self._starting.clear()
        return got

    def symbols(self) -> list[Symbol]:
        """Definitions in the lines being explained, read once."""
        if self._symbols is None:
            self._symbols = symbols_between(self.language, self.src, self.tree, *self.window) if self.tree is not None else []
            for s in self._symbols:
                self._starting.setdefault(s.start_line, []).append(s)
        return self._symbols

    def use(self, *ids: str) -> None:
        for i in ids:
            self.concepts.setdefault(i)

    # ---- conditions and short forms ----------------------------------------
    def _bounded(self, work: Callable[[], str], n: Node | None) -> str:
        """Expressions inside expressions are put into words only so far; deeper parts are shown as written."""
        if self._nest >= 7:
            return code(text(n)[:200])
        self._nest += 1
        try:
            return work()
        finally:
            self._nest -= 1

    def cond(self, n: Node | None, depth: int = 0, yes: bool = True) -> str:
        return self._bounded(lambda: self._cond(n, depth, yes), n) if self._nest < 7 else f"{code(text(n)[:200])} {'holds' if yes else 'does not hold'}"

    def _cond(self, n: Node | None, depth: int, yes: bool) -> str:
        """A question in words. ``if user:`` asks whether there is a user, not whether it "is" something."""
        while n is not None and n.type in ("parenthesized_expression", "expression", "condition_clause", "parenthesized_statements", "condition") and n.named_child_count == 1:
            n = n.named_children[0]
        if n is None:
            return "nothing in particular"
        t, raw = n.type, text(n) if n.end_byte - n.start_byte < MAX_PHRASE else ""
        if depth > 6 or not raw:
            return f"{self.phrase(n)} {'holds' if yes else 'does not hold'}"
        kids = [c for c in n.named_children if c.type not in COMMENT]
        loose, easy = self.language in _LOOSE, self.easy
        if t in _NOT and re.match(r"!|not\b", raw) and kids:
            return self.cond(kids[-1], depth + 1, not yes)
        if t in ("let_condition", "let_chain") or raw.startswith("let ") and self.language in ("rust", "swift"):
            m = re.match(r"^let\s+(?:Some|Ok|Err)?\(?\s*(?:mut\s+|ref\s+)?([\w, ]+?)\)?\s*=\s*(.+)$", raw, re.S)
            if m:
                kind = "an error" if raw.startswith("let Err") else "a value"
                return f"{code(m[2])} {'gives' if yes else 'does not give'} {kind}" + (f", called {code(m[1])} from here on" if yes else "")
        if t in _BINARY and len(kids) >= 2:
            left, right = fld(n, "left", "lhs") or kids[0], fld(n, "right", "rhs") or kids[-1]
            op = self.src[left.end_byte:right.start_byte].decode("utf-8", "replace").strip() if left != right else ""
            if op in ("&&", "and", "||", "or"):
                both = (op in ("&&", "and")) == yes
                return f"{self.cond(left, depth + 1, yes)} {'and' if both else 'or'} {self.cond(right, depth + 1, yes)}"
            empty = text(right).lower() in ("none", "null", "nil", "undefined", "nullptr")
            if empty and op in ("==", "===", "is", "!=", "!==", "is not"):
                there = (op in ("!=", "!==", "is not")) == yes
                who = self._operand(left)
                if self.language == "go" and re.fullmatch(r"\w*[eE]rr", text(left)):
                    return f"something went wrong ({who} holds an error)" if there else f"nothing went wrong ({who} is empty)"
                return f"{who} has a value" + (f" (is not {code(text(right))})" if easy else "") if there else f"{who} is missing" + (f" ({code(text(right))} means \"nothing here\")" if easy else "")
            if op in ("in", "not in") and right.type in ("tuple", "list", "set") and 0 < right.named_child_count <= 6:
                return f"{self.phrase(left, 1)} is {'one' if (op == 'in') == yes else 'none'} of {join([code(text(k)) for k in right.named_children])}"
            if op in OPS:
                m = re.match(r"^typeof\s+(.+)$", text(left))
                if m and re.match(r"^['\"]\w+['\"]$", text(right)):
                    return f"{code(m[1])} {'is' if ('!' not in op) == yes else 'is not'} of the type {code(text(right).strip(chr(39) + chr(34)))}"
                word = OPS[op] if yes else _NEGATED.get(op)
                if word:
                    return f"{self._operand(left)} {word} {self._operand(right)}"
        if t == "named_expression" and len(kids) == 2:
            self.use("walrus")
            return f"{self.phrase(kids[1], 1)}, remembered as {code(text(kids[0]))}, {self._truth(yes)}"
        if m := re.match(r"^([\w.$()]+)\s+instanceof\s+(?:final\s+)?([\w.<>?]+)(?:\s+(\w+))?$", raw):
            return f"{code(m[1])} {'is' if yes else 'is not'} a kind of {code(m[2])}" + (f", called {code(m[3])} from here on" if m[3] and yes else "")
        if t in CALL:
            _, name, args = self.call_parts(n)
            if name in ("equals", "Equals") and len(args) == 2 and re.match(r"(Objects|Object|string|String|Arrays)\.", raw):
                return f"{self.phrase(args[0], 1)} and {self.phrase(args[1], 1)} {'are' if yes else 'are not'} equal"
            if name in ("isinstance", "is_a?", "kind_of?") and args:
                who = self.phrase(args[0], 1) if name == "isinstance" else self._receiver(n)
                kinds = args[-1].named_children if args[-1].type == "tuple" else [args[-1]]
                return f"{who} {'is' if yes else 'is not'} a kind of {join([code(text(k)) for k in kinds[:4]], 'or')}"
            if name in _ASKS and (recv := self._receiver(n)):
                return _ASKS[name][0 if yes else 1].format(r=recv, a=self._arg(args[0], 1) if args else "it")
            if name == "hasattr" and len(args) == 2:
                return f"{self.phrase(args[0], 1)} {'has' if yes else 'has no'} attribute {code(text(args[1]).strip(chr(34) + chr(39)))}"
            if name == "callable" and args:
                return f"{self.phrase(args[0], 1)} {'can' if yes else 'cannot'} be used like a function"
            what = self._operand(n)
            if what.startswith("whether "):
                return what[8:] if yes else f"it is not true that {what[8:]}"
            answer = "says yes" if yes else "says no"
            if self.language in _LOOSE and not re.match(r"(is|has|can|should|does|was)(?![a-z])", name):
                answer += " or gives something" if yes else " or gives nothing"
            return f"{what} {answer}"
        if raw in ("true", "True"):
            return "always" if yes else "never"
        return f"{self.phrase(n, 1)} {self._truth(yes)}" if loose or t in _NAMES else f"{self.phrase(n, 1)} {'holds' if yes else 'does not hold'}"

    def _operand(self, n: Node) -> str:
        """One side of a question. A call is shown as written: its parts would bury the question."""
        core = n
        while core.type == "parenthesized_expression" and core.named_child_count == 1:
            core = core.named_children[0]
        if core.type in CALL:
            raw, _, args = self.call_parts(core)
            if raw not in _KNOWN.get(self.language, {}) and raw not in _PAIRS.get(self.language, {}):
                self.use("call")
                return code(text(core), 70)
        return self.phrase(n, 1)

    def _pieces(self, c: Node | None) -> tuple[str, list[Node]]:
        """The parts of a question joined by the same word: ("and", [a, b, c])."""
        word, parts, stack = "", [], [c] if c is not None else []
        while stack and len(parts) < 12:
            n = stack.pop()
            while n.type in ("parenthesized_expression", "condition_clause", "condition", "expression", "parenthesized_statements") and n.named_child_count == 1:
                n = n.named_children[0]
            kids = [k for k in n.named_children if k.type not in COMMENT]
            left, right = (fld(n, "left", "lhs") or kids[0], fld(n, "right", "rhs") or kids[-1]) if n.type in _BINARY and len(kids) >= 2 else (None, None)
            op = {"&&": "and", "and": "and", "||": "or", "or": "or"}.get(self.src[left.end_byte:right.start_byte].decode("utf-8", "replace").strip()) if left is not None and left != right else None
            if op and op == (word or op):
                word = op
                stack += [right, left]
            else:
                parts.append(n)
        return word, parts

    def _question(self, c: Node | None, yes: bool) -> str:
        """A condition for the reader: short ones in words, longer ones quoted and then taken apart."""
        word, parts = self._pieces(c)
        if len(parts) < 2:
            return self.cond(c, yes=yes)
        said = "; ".join(self._inner_question(p, yes) or self.cond(p, 1, yes) for p in parts)
        every = (word == "and") == yes
        lead = ("both of these hold" if len(parts) == 2 else f"all {len(parts)} of these hold") if every else "at least one of these holds"
        return f"{lead}: {said}"

    def _inner_question(self, c: Node, yes: bool) -> str:
        """A question inside a question: its parts are only named, because they are visible in the quoted source."""
        word, parts = self._pieces(c)
        if len(parts) < 2:
            return ""
        names = join([code(text(p), 60) for p in parts])
        return f"{'both' if len(parts) == 2 else 'all'} of {names} say {'yes' if yes else 'no'}" if (word == "and") == yes else f"at least one of {names} says {'yes' if yes else 'no'}"

    def _truth(self, yes: bool, typed: str = "is true", typed_no: str = "is false") -> str:
        if self.language in _LOOSE:
            return "is true or not empty" if yes else "is false, empty or missing"
        if self.language in ("ruby", "lua"):
            return "is true or present" if yes else "is false or missing"
        if self.language in ("c", "cpp"):
            return "is true (not zero)" if yes else "is false (zero)"
        return typed if yes else typed_no

    def _receiver(self, n: Node) -> str:
        raw, name, _ = self.call_parts(n)
        recv = re.sub(r"(\.|->|::|\?\.)?" + re.escape(name) + "$", "", raw)
        return code(recv) if recv else ""

    def gist(self, node: Node | None, depth: int = 0) -> str:
        """What a statement does, as a short instruction that can stand inside a sentence."""
        if node is None:
            return "do nothing"
        n = self.unwrap(node)
        t, raw = n.type, text(n) if n.end_byte - n.start_byte < MAX_PHRASE else ""
        if depth > 2:
            return "do some more steps"
        if self._func_value(n) is not None or t in FUNC:
            s = self.symbol_at(node)
            return f"define the helper {code(s.name if s else text(fld(n, 'name', 'left')))}"
        if t in COND | LOOP:
            body = [b for b in self.body_of(n) if b.type not in COMMENT]
            inner = self.gist(body[0], depth + 1) if body else "do nothing"
            if len(body) > 1 and body[-1].type not in COMMENT:
                last = self.gist(body[-1], depth + 1)
                inner += f", and then {last}" if len(body) == 2 else f", do {len(body) - 2} more thing{'s' if len(body) > 3 else ''}, and then {last}"
            if t in LOOP:
                style, item, coll = self._loop_parts(n)
                if style == "each" and coll is not None:
                    return f"for each {code(self.item_name(item))} in {self.phrase(coll, 1)}, {inner}"
                if style == "while":
                    return f"{'until' if t.startswith(('until', 'repeat')) else 'as long as'} {self.cond(coll)}, {inner}"
                return f"again and again, {inner}"
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            if t == "guard_statement":
                return f"make sure that {self.cond(c)}, or else {inner}"
            asked = self._question(c, not t.startswith("unless"))
            return f"{self._before(n)}if {f'({asked})' if ': ' in asked else asked}, {inner}"
        if t in RETURN or t in JUMP and raw.startswith("return") or raw.startswith("return") and t != "return_type":
            v = self._returned(n)
            return "stop here" if v is None else f"hand back {self.value_phrase(v)}"
        if t in THROW or raw.startswith("throw "):
            v = next((c for c in n.named_children if c.type not in COMMENT), None)
            return f"stop and report a problem: {self.phrase(v, 1)}" if v is not None else "pass the problem on"
        if t in TRY and self.language not in ("rust", "swift"):
            body = [b for b in self.body_of(n) if b.type not in COMMENT]
            return f"try to {self.gist(body[0], depth + 1)}, ready to react if that fails" if body else "try something"
        if t in SWITCH:
            v = fld(n, "value", "subject", "condition") or (n.named_children[0] if n.named_children else None)
            return f"look at {self.phrase(v, 1)} and pick the matching case"
        if self._is_tail(n):
            return f"hand back {self.phrase(n)}"
        said = _first_sentence(self.describe(node)).rstrip(".")
        return said[:1].lower() + said[1:]

    def _before(self, n: Node) -> str:
        """Go: ``if err := save(); err != nil`` runs a step before asking."""
        init = fld(n, "initializer")
        return f"{self.gist(init, 2)}; then " if init is not None and n.type in COND and init.type in ASSIGN else ""

    def _returned(self, n: Node) -> Node | None:
        if n.type == "call":
            return fld(n, "arguments")
        kids = [c for c in n.named_children if c.type not in COMMENT]
        return (kids[-1] if n.type in JUMP else kids[0]) if kids else None

    def value_phrase(self, v: Node) -> str:
        """A returned value. Go returns a result and an error side by side."""
        parts = [c for c in v.named_children if c.type not in COMMENT] if v.type == "expression_list" else []
        if self.language == "go" and len(parts) >= 2:
            head, last = parts[:-1], text(parts[-1])
            if last == "nil":
                return f"{join([self.phrase(p, 1) for p in head])}, and no error"
            if re.search(r"(?i)err|errorf|errors\.", last):
                blank = all(re.fullmatch(r"nil|\"\"|0|false|\w+\{\}", text(p)) for p in head)
                return f"the error {self.phrase(parts[-1], 1)}" + (" and no result" if blank else f", together with {join([self.phrase(p, 1) for p in head])}")
        if len(parts) >= 2:
            return join([self.phrase(p, 1) for p in parts])
        return self.phrase(v)

    @staticmethod
    def _alternative(n: Node) -> bool:
        """Java, Go and C write the other branch without a node of its own."""
        p = n.parent
        return p is not None and p.type in COND and p.child_by_field_name("alternative") == n

    def _same_line(self, n: Node) -> str:
        """``if (x) return y;`` keeps its only step on the line of the question."""
        body = [b for b in self.body_of(n) if b.type not in COMMENT]
        return self.gist(body[0], 1) if len(body) == 1 and first_line(body[0]) == last_line(body[0]) == first_line(n) else ""

    def _in_one_line(self, n: Node, head: str) -> str:
        """A whole block on one line has no "steps below" to point to."""
        if n.type in FUNC:
            steps = [b for b in self.body_of(n) if b.type not in COMMENT]
            return f"{head} What it does: {'; then '.join(self.gist(b, 1) for b in steps[:4])}." if steps else head
        out = sentence(self.gist(n))
        for c in n.named_children:
            if c.type in CATCH | FINALLY:
                steps = [b for b in self.body_of(c) if b.type not in COMMENT]
                out += " " + self.describe(c).replace("do this.", f"{'; then '.join(self.gist(b, 1) for b in steps[:3]) or 'do nothing'}.").replace("always do this at the end.", f"always {'; then '.join(self.gist(b, 1) for b in steps[:3])}.")
        return out

    def setters(self) -> dict[str, str]:
        """React: setName -> name, for the pairs that this file really gets from useState."""
        if self._setters is None:
            found = re.findall(rb"\[\s*(\w{1,60})\s*,\s*(set\w{1,60})\s*\]\s*=\s*(?:React\.)?useState\b", self.src) if b"useState" in self.src else []
            self._setters = {s.decode(): v.decode() for v, s in found}
        return self._setters

    # ---- expressions ------------------------------------------------------
    def phrase(self, n: Node | None, depth: int = 0) -> str:
        return self._bounded(lambda: self._phrase(n, depth), n)

    def _phrase(self, n: Node | None, depth: int) -> str:
        """Say what an expression means, in words."""
        if n is None:
            return "nothing"
        t, raw = n.type, text(n)
        if depth > 3 or n.end_byte - n.start_byte > MAX_PHRASE:
            return code(raw)
        kids = [c for c in n.named_children if c.type not in COMMENT]
        if t in ("parenthesized_expression", "expression_list", "expression_statement", "argument", "value_argument", "parenthesized_statements",
                 "expression", "variable_list", "variable_declaration", "condition_clause", "pattern", "directly_assignable_expression") and len(kids) == 1:
            return self.phrase(kids[0], depth + 0.05)
        if NUMBER.match(raw) or re.match(r"^[\w$@]+$", raw):
            low = raw.lower()
            if low in ("none", "null", "nil", "undefined", "nullptr"):
                return f"nothing ({code(raw)})" if self.easy else code(raw)
            return code(raw)
        if re.match(r"^(\[\]|list\(\)|\{\}|dict\(\)|set\(\)|new \w+(<.*>)?\(\)|vec!\[\]|array\(\))$", raw):
            kind = "list" if raw.startswith(("[", "list", "vec", "array")) else "dictionary" if raw.startswith(("{", "dict")) else ""
            if kind:
                self.use("list" if kind == "list" else "mapping")
                return f"an empty {kind if self.language not in ('javascript', 'typescript', 'tsx', 'jsx') or kind == 'list' else 'object'}"
        if "string" in t or t in ("template_literal", "encapsed_string", "raw_string"):
            if self.language == "sql" and NUMBER.match(raw):
                return code(raw)
            if filled := self._gaps(raw):
                self.use("text")
                return f"the text {code(raw)} with {join([code(f) for f in filled])} filled in"
            return f"the text {code(raw)}" if self.easy else code(raw)
        if t in ("await_expression", "await"):
            self.use("async")
            inner = self.phrase(kids[0], depth + 1) if kids else ""
            return f"{inner} (waiting until it is ready)" if self.easy else f"the awaited result of {inner}"
        if t in ("not_operator", "unary_expression", "prefix_expression", "unary_op_expression", "unary") and re.match(r"!|not\b", raw) and kids:
            return f"whether {self.cond(kids[-1], 1, yes=False)}"
        if t in ("unary_expression", "prefix_expression", "unary_op_expression", "pointer_expression", "reference_expression") and kids and (said := self._sign(raw, kids[-1], depth)):
            return said
        if t in ("spread_element", "list_splat", "dictionary_splat", "variadic_argument", "splat_argument") and kids:
            self.use("spread")
            return f"everything in {self.phrase(kids[0], depth + 1)}"
        if t in ("regex", "regex_literal"):
            self.use("regex")
            return f"the text pattern {code(raw)}"
        if t == "try_expression" and self.language == "rust" and kids:
            self.use("propagate")
            return f"{self.phrase(kids[0], depth + 1)} (stopping here if it failed)"
        if t == "try_expression" and self.language == "swift" and kids:
            return self.phrase(kids[-1], depth + 1)
        if t == "macro_invocation" and raw.startswith("format!"):
            self.use("text")
            return f"the text {code(raw[8:-1])} with its gaps filled in"
        if t == "named_expression" and len(kids) == 2:
            self.use("walrus")
            return f"{self.phrase(kids[1], depth + 1)}, also remembered as {code(text(kids[0]))}"
        if t in ("binary_operator", "binary_expression", "comparison_operator", "boolean_operator", "binary", "infix_expression", "comparison_expression",
                 "additive_expression", "multiplicative_expression", "conjunction_expression", "disjunction_expression", "logical_expression",
                 "equality_expression", "logical_and_expression", "logical_or_expression", "relational_expression"):
            if len(kids) == 1:
                return self.phrase(kids[0], depth)
            left = fld(n, "left", "lhs") or (kids[0] if kids else None)
            right = fld(n, "right", "rhs") or (kids[-1] if kids else None)
            if left is not None and right is not None and left != right:
                op = self.src[left.end_byte:right.start_byte].decode("utf-8", "replace").strip()
                if op in ("||", "or", "??", "?:") and (self.language in _LOOSE | {"ruby", "lua", "kotlin", "csharp", "swift"}) and t != "comparison_operator":
                    self.use("fallback")
                    missing = "missing" if op in ("??", "?:") else "missing, empty or false" if self.language in _LOOSE else "missing or false"
                    return f"{self.phrase(left, depth + 1)}, or {self.phrase(right, depth + 1)} if that is {missing}"
                if op == "&&" and right.type.startswith("jsx") or op == "&&" and "jsx" in (right.named_children[0].type if right.named_children else ""):
                    return f"{self.phrase(right, depth + 1)}, shown only if {self.cond(left, 1)}"
                if op == "/" and self.language == "python" and (_PATHLIKE.search(text(left)) or "string" in right.type):
                    return f"the path {code(raw)}"
                if op in OPS and OPS[op].startswith(("is ", "matches")) or op in ("&&", "and"):
                    return f"whether {self.cond(n, 1)}"
                if op in OPS:
                    if op == "%" and "string" in left.type:
                        return f"the text {code(text(left))} with {self.phrase(right, depth + 1)} filled in"
                    if op == "%" and self.easy:
                        return f"the remainder when {self.phrase(left, depth + 1)} is divided by {self.phrase(right, depth + 1)}"
                    return f"{self.phrase(left, depth + 1)} {OPS[op]} {self.phrase(right, depth + 1)}"
        if t in ("conditional_expression", "ternary_expression", "conditional"):
            self.use("condition")
            if self.language == "python" and len(kids) == 3:
                a, c, b = kids
            else:
                c, a, b = fld(n, "condition"), fld(n, "consequence"), fld(n, "alternative")
            self.use("ternary")
            return f"{self.phrase(a, depth + 1)} if {self.cond(c, 1)}, otherwise {self.phrase(b, depth + 1)}"
        if t in ("list_comprehension", "set_comprehension", "dictionary_comprehension", "generator_expression"):
            self.use("comprehension")
            clause = next((c for c in kids if c.type == "for_in_clause"), None)
            cond = next((c for c in kids if c.type == "if_clause"), None)
            if clause is not None:
                out = {"list": "a new list", "set": "a new set", "dict": "a new dictionary", "gene": "a series"}[t[:4]]
                var, src = fld(clause, "left"), fld(clause, "right")
                keep = f" (keeping only those where {self.cond(cond.named_children[0], 1)})" if cond is not None else ""
                body = fld(n, "body") or kids[0]
                same = text(body) == text(var)
                return f"{out} made by going through {self.phrase(src, depth + 1)}{keep}" + ("" if same else f" and computing {self.phrase(body, depth + 1)} for each {code(text(var))}")
        if t in ("lambda", "arrow_function", "lambda_expression", "function_expression", "closure_expression", "anonymous_function", "lambda_literal", "func_literal"):
            self.use("lambda")
            params = fld(n, "parameters", "parameter")
            body = fld(n, "body")
            ptxt = re.sub(r"^\(|\)$", "", text(params)).strip("| ") if params is not None else ""
            takes = f" that takes {code(ptxt)}" if ptxt else ""
            simple = body is not None and body.type not in BODY
            inside = [b for b in self._flatten(body) if b.type not in COMMENT] if body is not None and not simple and depth < 1.5 else []
            if 0 < len(inside) <= 2:
                return f"a small function{takes}, which will {' and then '.join(self.gist(b, 1) for b in inside)}"
            return f"a {'small ' if n.end_byte - n.start_byte < 200 else ''}function{takes}" + (f" and gives back {self.phrase(body, depth + 1)}" if simple else "")
        if t in ("subscript", "subscript_expression", "index_expression", "element_reference", "bracket_index_expression", "element_access_expression"):
            obj = fld(n, "value", "object", "operand", "array", "expression", "argument") or (kids[0] if kids else None)
            idx = fld(n, "subscript", "index", "indices") or (kids[-1] if kids else None)
            if obj is not None and len(kids) > 1 and (part := self._slice(n, obj, depth)):
                return part
            if obj is not None and idx is not None and len(kids) > 1:
                which = {"0": "the first", "-1": "the last", "1": "the second"}.get(text(idx).strip("[] ")) if self.language not in ("r", "lua") else None
                if which:
                    return f"{which} entry of {self.phrase(obj, depth + 1)}"
                key = self.phrase(idx, depth + 1)
                return f"the entry {key} of {self.phrase(obj, depth + 1)}" if re.fullmatch(r"(the text )?`[^`]*`", key) else f"the entry of {self.phrase(obj, depth + 1)} that is stored under {key}"
        if t in ("attribute", "member_expression", "field_expression", "selector_expression", "member_access_expression", "navigation_expression", "field_access"):
            if m := re.fullmatch(r"type\((.+)\)\.__name__", raw):
                return f"the name of the kind of thing that {code(m[1])} is"
            if "?." in raw and len(raw) < 80:
                self.use("optional_chaining")
                return f"{code(raw)}, or nothing if a part before `?.` is missing" if self.easy else code(raw)
            m = re.match(r"^([\w$@]+(?:\(\))?)(?:\.|->|::)([\w$]+)$", raw)
            if m and self.easy and m[1] not in ("self", "this", "$this"):
                return f"the {code(m[2])} of {code(m[1])}"
            return code(raw)
        if t in ("list", "array", "array_literal", "list_literal", "array_expression"):
            self.use("list")
            return f"a list holding {join([self.phrase(k, depth + 1) for k in kids])}" if len(kids) <= 3 else f"a list of {len(kids)} items"
        if t == "array_creation_expression" and kids and self.language == "php":
            named = [text(k.named_children[0]) for k in kids if k.named_child_count == 2 and "=>" in text(k)[:300]]
            self.use("mapping" if named else "list")
            if named:
                return f"a set of named values ({join([code(k, 24) for k in named[:5]])}{', …' if len(named) > 5 else ''})"
            return f"a list holding {join([self.phrase(k.named_children[0] if k.named_children else k, depth + 1) for k in kids])}" if len(kids) <= 3 else f"a list of {len(kids)} items"
        if t == "struct_expression":
            fields = [text(c.named_children[0]) for c in (fld(n, "body").named_children if fld(n, "body") is not None else []) if c.named_children]
            return f"a new {code(text(fld(n, 'name')))}" + (f" with {join([code(k, 24) for k in fields[:5]])}{' and more' if len(fields) > 5 else ''} filled in" if fields else "")
        if t in ("dictionary", "object", "object_expression", "hash", "composite_literal"):
            self.use("mapping")
            made = text(fld(n, "type")) if t == "composite_literal" else ""
            if re.match(r"^\[", made):
                return f"a new list of type {code(made)}"
            keys = [text(fld(k, "key", "name") or k.named_children[0]) for k in kids if k.type in ("pair", "keyed_element") and k.named_children]
            if made:
                return f"a new {code(made)}" + (f" with {join([code(k, 24) for k in keys[:5]])} filled in" if keys else "")
            wide = [text(k.named_children[0]) for k in kids if k.type in ("spread_element", "dictionary_splat") and k.named_children]
            also = f", together with everything in {join([code(w, 30) for w in wide[:3]])}" if wide else ""
            return f"a set of named values ({join([code(k, 24) for k in keys[:5]])}{', …' if len(keys) > 5 else ''}){also}" if keys else code(raw)
        if t.startswith("jsx_"):
            self.use("component")
            tag = re.match(r"<\s*([\w.]*)", raw)
            return f"a {code('<' + (tag[1] if tag else '') + '>')} element on the screen"
        if t in NEW or t in CALL:
            return self.call_phrase(n, depth)
        if t in ("as_expression", "satisfies_expression", "non_null_expression", "cast_expression", "type_cast_expression") and kids:
            return self.phrase(kids[-1] if t.startswith(("cast", "type_cast")) else kids[0], depth)
        if t in ("tuple", "tuple_expression") and kids:
            return join([self.phrase(k, depth + 1) for k in kids[:6]]) + (f" and {len(kids) - 6} more" if len(kids) > 6 else "")
        return code(raw)

    def _gaps(self, raw: str) -> list[str]:
        """The parts of a text that the language replaces by values; braces mean nothing in an ordinary text."""
        prefix, rx = _GAPS.get(self.language, ("$^", ""))
        return re.findall(rx, raw)[:3] if re.match(prefix, raw) else []

    def _sign(self, raw: str, inner: Node, depth: int) -> str:
        """The short signs written in front of a value."""
        what = self.phrase(inner, depth + 1)
        if raw.startswith("-") and self.language != "bash":
            return f"minus {what}" if not NUMBER.match(raw) else code(raw)
        if raw.startswith("typeof "):
            return f"the kind of value that {what} is"
        if raw.startswith("<-"):
            self.use("channel")
            return f"the next value that arrives through {what}"
        if raw.startswith("&") and self.language in ("go", "c", "cpp"):
            self.use("pointer")
            return f"{what}, given as its place in memory" if inner.type in ("composite_literal", "compound_literal_expression") else f"the place in memory of {what}"
        if raw.startswith("&") and self.language == "rust":
            self.use("ownership")
            return f"{what}, lent {'so that it can be changed' if raw.startswith('&mut') else 'for reading'}"
        if raw.startswith("*") and self.language in ("go", "c", "cpp", "rust"):
            self.use("pointer" if self.language != "rust" else "ownership")
            return f"the value that {what} points to"
        return ""

    def _slice(self, n: Node, obj: Node, depth: int) -> str:
        part = n if n.type == "slice_expression" else next((c for c in n.named_children[1:] if c.type == "slice"), None)
        if part is None:
            return ""
        self.use("slice")
        inside = text(part) if part is not n else self.src[obj.end_byte: n.end_byte].decode("utf-8", "replace").strip("[] \n")
        of, bits = self.phrase(obj, depth + 1), [b.strip() for b in inside.split(":")]
        if len(bits) not in (2, 3) or any(re.search(r"[\[\](){},]", b) for b in bits):
            return f"the part {code('[' + inside + ']')} of {of}"
        a, b, step = bits[0], bits[1], bits[2] if len(bits) == 3 and self.language == "python" else ""
        if step:
            return f"{of} in reverse order" if (a, b, step) == ("", "", "-1") else f"every {code(step)}th entry in the part {code('[' + inside + ']')} of {of}" if step.isdigit() and int(step) > 3 else f"the part {code('[' + inside + ']')} of {of}"
        if not a and not b:
            return f"a copy of {of}" if self.language == "python" else f"all of {of}"
        if not a:
            return f"{of} without its last {code(b[1:])}" if b.startswith("-") else f"the first {code(b)} of {of}"
        if not b:
            return f"the last {code(a[1:])} of {of}" if a.startswith("-") else f"{of} without its first {code(a)}"
        return f"the part of {of} from position {code(a)} up to, but not including, {code(b)}"

    def call_parts(self, n: Node) -> tuple[str, str, list[Node]]:
        callee = fld(n, "function", "method", "name", "constructor", "type", "macro", "command_name") or (n.named_children[0] if n.named_children else None)
        obj = fld(n, "object", "receiver", "scope")
        raw = text(callee)
        if obj is not None and callee is not None and not raw.startswith(text(obj)):
            link = "::" if n.type.startswith("scoped") else "->" if self.language == "php" else "."
            raw = f"{text(obj)}{link}{raw}"
        args = fld(n, "arguments")
        if args is None:
            args = next((c for c in n.named_children if c.type in ("argument_list", "arguments", "call_suffix")), None)
        if args is not None and args.type == "call_suffix" and args.named_children:
            args = args.named_children[0]
        items = [a for a in args.named_children if a.type not in COMMENT] if args is not None else []
        if n.type == "command":
            items = [c for c in n.children_by_field_name("argument")]
        name = re.split(r"\.|::|->|\?\.", re.sub(r"\(.*\)", "", raw, flags=re.S))[-1].strip()
        return raw, name, items

    def call_phrase(self, n: Node, depth: int = 0) -> str:
        raw, name, args = self.call_parts(n)
        self.use("call")
        if not self.easy and n.end_byte - n.start_byte <= 400 and not any(a.type in _LAMBDAS for a in args):
            for a in args:
                self.phrase(a, depth + 1)  # for the ideas it contains
            return code(text(n), 90)
        given = [self._arg(a, depth) for a in args[:3]]
        with_ = f" with {join(given)}" + (" and more" if len(args) > 3 else "") if given else ""
        recv = re.sub(r"(\.|->|::|\?\.)?" + re.escape(name) + "$", "", raw)
        if n.type in NEW:
            return f"a new {code(name)}{with_}"
        if self.language == "rust" and name == raw and name in ("Ok", "Err", "Some") and len(args) == 1:
            if text(args[0]) == "()":
                return "success"
            return {"Ok": "success, with {0}", "Err": "a failure: {0}", "Some": "{0}"}[name].format(given[0])
        known = (_KNOWN if len(args) == 1 else _PAIRS if len(args) == 2 else {}).get(self.language, {}).get(raw)
        if known and not any(a.type in ("list_splat", "spread_element", "keyword_argument", "dictionary_splat", "variadic_argument") for a in args):
            return given[0] if known.startswith("whether {0} is") and given[0].startswith("whether ") else known.format(*given)
        if n.type == "macro_invocation":
            self.use("macro")
        if recv and depth < 3:
            hof = {"map": "a new list made by changing each item of {r} using {a}", "filter": "only the items of {r} that pass {a}",
                   "find": "the first item of {r} that passes {a}", "reduce": "one value built by combining every item of {r}",
                   "some": "whether at least one item of {r} passes {a}", "every": "whether every item of {r} passes {a}",
                   "join": "the pieces of {r} joined into one text", "slice": "a part of {r}", "concat": "{r} with {a} added at the end", "includes": "whether {r} contains {a}", "startsWith": "whether {r} begins with {a}",
                   "endsWith": "whether {r} ends with {a}", "startswith": "whether {r} begins with {a}", "endswith": "whether {r} ends with {a}", "items": "all names and values in {r}, in pairs", "keys": "the names of all entries in {r}", "values": "the values of all entries in {r}", "split": "{r} cut into pieces", "trim": "{r} without spaces around it",
                   "strip": "{r} without spaces around it", "toUpperCase": "{r} in capital letters", "upper": "{r} in capital letters",
                   "toLowerCase": "{r} in small letters", "lower": "{r} in small letters", "json": "the data inside {r}"}
            js = self.language in ("javascript", "typescript", "tsx", "jsx")
            if name in hof and (js and name not in ("items", "keys", "values") or name in ("strip", "upper", "lower", "split", "json", "startswith", "endswith") or name in ("items", "keys", "values") and not args and self.language == "python") and len(recv) < 40:
                if name in ("map", "filter"):
                    self.use("comprehension")
                return hof[name].format(r=code(recv), a=given[0] if given else "")
        new_like = name[:1].isupper() and name.lower() != name.upper() and not name.isupper() and self.language in ("python", "kotlin", "swift", "dart", "ruby")
        if new_like and not recv:
            return f"a new {code(name)}{with_}"
        note = self.purpose_of(name) if depth == 0 and self._nest <= 2 else ""
        does = naming.clause(note) if len(note) < 110 else ""
        about = f", which {does}," if does else ""
        called = self._short_callee(raw)
        return f"the result of {called}{about}{with_}" if self.easy else f"{called} called{with_}" if with_ else f"the result of {called}"

    def _arg(self, a: Node, depth: int) -> str:
        if a.type == "tuple" and a.named_child_count > 1:
            return f"({', '.join(code(text(k), 30) for k in a.named_children[:8])}{', …' if a.named_child_count > 8 else ''})"
        k, v = fld(a, "name"), fld(a, "value")
        if a.type in ("keyword_argument", "named_argument") and k is not None and v is not None:
            return f"{code(text(k))} set to {self.phrase(v, depth + 1)}"
        return self.phrase(a, depth + 1)

    # ---- statements -------------------------------------------------------
    def _loop_parts(self, n: Node) -> tuple[str, Node | None, Node | None]:
        """Return (style, item, collection-or-condition)."""
        t = n.type
        clause = next((c for c in n.named_children if c.type in ("range_clause", "for_generic_clause", "enumerators", "for_loop_parts", "for_clause", "for_numeric_clause")), None)
        if t.startswith(("while", "until", "do", "repeat")):
            return "while", None, fld(n, "condition") or next((c for c in n.named_children if c.type not in BODY), None)
        if t == "loop_expression":
            return "forever", None, None
        if clause is not None:
            if clause.type == "range_clause":
                return "each", fld(clause, "left"), fld(clause, "right")
            if clause.type == "for_generic_clause":
                return "each", clause.named_children[0], clause.named_children[-1]
            if clause.type == "enumerators":
                e = clause.named_children[0]
                return "each", e.named_children[0], e.named_children[-1]
            if clause.type == "for_loop_parts" and ";" not in text(clause):
                return "each", fld(clause, "name"), fld(clause, "value")
            if clause.type == "for_clause":
                return "count", None, clause
            return "count", None, clause
        head = self.src[n.start_byte: (fld(n, "body").start_byte if fld(n, "body") is not None else n.end_byte)].decode("utf-8", "replace")
        if ";" in head and fld(n, "initializer", "init", "condition") is not None:
            return "count", None, n
        item = fld(n, "left", "variable", "pattern", "item", "name", "declarator")
        coll = fld(n, "right", "value", "sequence", "collection")
        if t == "foreach_statement" and coll is None or coll is None or item is None:
            named = [c for c in n.named_children if c.type not in BODY and c.type not in COMMENT]
            if self.language == "php" and len(named) >= 2:
                coll, item = named[0], named[1]
            elif len(named) >= 2:
                item, coll = item or named[0], coll or named[-1]
            elif t == "for_statement" and self.language == "go":
                return "while" if named else "forever", None, named[0] if named else None
        return "each", item, coll

    @staticmethod
    def item_name(item: Node | None) -> str:
        return re.sub(r"^(_\s*,\s*|[*&\s]+)", "", text(item))

    def body_of(self, n: Node) -> list[Node]:
        b = fld(n, "body", "consequence", "block") or next((c for c in n.named_children if c.type in BODY and c.type not in ELSE), None)
        if b is None:
            if self.language == "bash" and n.type in COND | ELIF | ELSE:
                cond = fld(n, "condition")
                return [c for c in n.named_children if c != cond and c.type not in ELSE | ELIF]
            return []
        return self._flatten(b)

    def _flatten(self, b: Node, level: int = 0) -> list[Node]:
        if b.type not in BODY:
            return [b]
        out = []
        for c in b.named_children:
            inner = c.type in ("statement_list", "statements", "block", "script_block_body", "body_statement", "function_body") and level < MAX_NEST
            out += self._flatten(c, level + 1) if inner else [c]
        return out

    def running(self, loop: Node) -> tuple[str, str]:
        """(name, kind) of what a loop builds up, or two empty texts.

        It counts only when the same storage survives from one pass to the next. A part of the loop variable, or of a
        name that gets a new value in the body, is a different thing on every pass.
        """
        fresh: set[str] | None = None
        for s in self.body_of(loop):
            s = self.unwrap(s)
            if s.type not in AUG | ASSIGN | {"binary_operator", "infix_expression"} or s.end_byte - s.start_byte > 2000:
                continue
            m = re.match(r"^\s*(\*?[@$\w.\[\]'\"\->:]+?)\s*(?:(\+|-|\*|/|\||&|\.|\^|%)=(?!=)|(?:=|<-)\s*\1\s*([+\-*])(?!=))\s*(.*)$", text(s), re.S)
            if not m:
                continue
            target, op, step = m[1].lstrip("*"), m[2] or m[3], m[4].strip(" ;\n)")
            if fresh is None:
                fresh = self._fresh(loop)
            root = re.match(r"[@$]*\w*", target)[0]
            if root in fresh:
                continue
            keys = re.findall(r"\[([^\]]*)\]", target)
            if any(k in fresh for key in keys for k in re.findall(r"[@$]?\w+", re.sub(r"'[^']*'|\"[^\"]*\"", "", key))):
                return target.split("[")[0], "tally"
            if op == "-":
                return target, "remainder"
            return target, "count" if op == "+" and step == "1" else {"+": "total", "*": "product"}.get(op, "combined") if not re.match(r"[\"'`]|[fF][\"']|\[", step) else "combined"
        return "", ""

    def _fresh(self, loop: Node) -> set[str]:
        """Names that hold something new on each pass: the loop's own, and those given a value in its body."""
        style, item, clause = self._loop_parts(loop)
        head = text(item) if style == "each" else text(clause).split(";")[0].split("{")[0] if style == "count" else ""
        names = set(re.findall(r"[@$]?\w+", head))
        stack, budget = list(self.body_of(loop)), 3000
        while stack and (budget := budget - 1) > 0:
            n = stack.pop()
            if n.type in LOOP:
                _, inner, _ = self._loop_parts(n)
                names |= set(re.findall(r"[@$]?\w+", text(inner)[:200]))
            if n.type in ASSIGN:
                left = fld(n, "left", "name", "pattern", "lhs", "target", "declarator")
                whole = text(n)[:600]
                name = text(left)[:200] if left is not None else (m[1] if (m := re.match(r"^(?:val|var|let|const|local|my)?\s*([@$]?\w+)\s*(?::[^=]*)?=", whole)) else "")
                rest = whole[whole.find(name) + len(name):].lstrip() if name else ""
                keeps = re.match(r"[+\-*/|&.^%]+=", rest) or re.match(rf"(?:=|<-)\s*{re.escape(name)}\s*[+\-*]", rest)
                if re.fullmatch(r"[*&]?[@$]?\w+(\s*,\s*[@$]?\w+)*|[(\[{][\w\s,$]+[)\]}]", name) and not keeps:
                    names |= set(re.findall(r"[@$]?\w+", name))
            if n.type not in FUNC:
                stack.extend(c for c in children_of(n) if c.is_named)
        return names

    def unwrap(self, n: Node) -> Node:
        while n.type in WRAP and n.named_child_count:
            inner = fld(n, "definition", "declaration", "value") or next((c for c in n.named_children if c.type not in COMMENT and c.type != "decorator"), None)
            if inner is None:
                break
            n = inner
        return n

    def _comment(self, raw: str) -> str:
        """Comments are quoted: often they are the only place that says why something is done."""
        said = re.sub(r"\s+", " ", _clean_comment(raw)).strip(" -=#*/")
        if TOOL_NOTE.match(said):
            return "An instruction for a programming tool. It changes nothing in the running program." if self.easy else f"Tool directive: {code(said, 90)}."
        if not re.search(r"\w{2}", said):
            return "A line that only separates parts of the code for the eye." if self.easy else "Separator comment."
        said = said if len(said) <= 260 else said[:259].rsplit(" ", 1)[0] + "…"
        if not self.easy:
            return f"Comment: “{said}”"
        return f"A note for people: “{said}”" + self._once("comment", " Notes like this explain the code; the computer skips them.")

    def describe(self, node: Node, depth: int = 0) -> str:
        """One sentence (or two) for the statement's own line, not its nested body."""
        n = self.unwrap(node)
        t, raw = n.type, text(n)
        e = self.easy
        if t == "php_tag":
            return "From here on, the file contains PHP code." if e else "Opens PHP mode."
        if t in COMMENT:
            return self._comment(raw)
        if self._is_tail(n):
            self.use("return")
            return f"Hand back {self.phrase(n)}. The last value of a function is its answer here, without the word return." if e else f"Evaluates to {self.phrase(n)}, the function's result."
        if t in LOOP:
            self.use("loop")
            style, item, coll = self._loop_parts(n)
            if self.running(n)[1] in _ONE_RESULT:
                self.use("accumulator")
            if style == "each":
                i, c = code(self.item_name(item)), self.phrase(coll)
                if e:
                    return f"Go through {c} one at a time. Each time round, the current one is called {i}, and the indented steps below are done with it."
                if self.level == "advanced":
                    return f"Iterates {c} through its iterator as {i}; linear in its size."
                return f"Iterate over {c}, binding each element to {i}."
            if style == "while":
                until = t.startswith(("until", "repeat"))
                c = self.phrase(coll)
                if e:
                    return f"Keep repeating the steps below {'until' if until else 'as long as'} {self.cond(coll)}."
                c = self.cond(coll)
                return f"Loop {'until' if until else 'while'} {c}; the condition is re-evaluated before each pass." if not t.startswith("do") else f"Run the body, then repeat while {c}."
            if style == "count":
                parts = [p.strip() for p in re.sub(r"^\s*for\s*\(?", "", text(coll).split("{")[0]).rstrip(") ").split(";")]
                if len(parts) >= 3:
                    return f"Count with a loop: start with {code(parts[0])}, keep going while {code(parts[1])}, and do {code(parts[2])} after each round." if e else f"Counted loop: init {code(parts[0])}, condition {code(parts[1])}, step {code(parts[2])}."
                return f"Count through {code(text(coll))}."
            return "Repeat the steps below forever, until something inside stops it."
        if t in COND or t in ELIF:
            self.use("condition")
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            neg = t.startswith("unless")
            p = self._question(c, not neg)
            shown = f" {code(text(c), 100)}" if ": " in p else ""
            if self.language == "swift" and t == "guard_statement":
                return f"Make sure that {p}; if not, leave early."
            start = "Otherwise, check whether" if t in ELIF or self._alternative(n) else "Check whether"
            before = self._before(n)
            if short := self._same_line(n):
                other = " Otherwise, do the part after `else`." if e and fld(n, "alternative") is not None else ""
                return sentence(f"{'Otherwise, ' if start[0] == 'O' else ''}{before}if {p}, {short}") + other
            if e:
                if shown:
                    return sentence(f"{before}{start[0].lower() + start[1:]}{shown}, which means that {p}. Only if so, do the steps below")
                return sentence(f"{before}{start[0].lower() + start[1:]} {p}. Only if so, do the steps below")
            return sentence(f"{before}{'else, branch' if start[0] == 'O' else 'branch'} on {code(text(c), 100)}: {p}")
        if t in BODY and self._alternative(n):
            return "If none of the checks above were true, do this instead." if e else "Fallback branch."
        if t in ELSE:
            only = [b for b in n.named_children if b.type not in COMMENT]
            if len(only) == 1 and only[0].type in COND and first_line(only[0]) == first_line(n):  # else if
                return "Otherwise: " + self.describe(only[0], depth + 1) if depth < 3 else "Otherwise, check the next question."
            return "If none of the checks above were true, do this instead." if e else "Fallback branch."
        if t in SWITCH:
            self.use("switch")
            v = fld(n, "value", "subject", "condition") or (n.named_children[0] if n.named_children else None)
            return f"Look at {self.phrase(v)} and pick the matching case below." if e else f"Dispatch on {self.phrase(v)}."
        if t in CASE:
            return f"When it matches {code(re.split(r'=>|:|->', raw.replace('case ', '', 1), maxsplit=1)[0], 50)}." if not raw.startswith(("default", "else", "_")) else "When nothing else matched."
        if t in RETURN or t in JUMP and raw.startswith("return") or raw.startswith("return") and t != "return_type":
            self.use("return")
            v = self._returned(n)
            if v is None:
                return "Stop here and go back to whoever called this." if e else "Early return with no value."
            return f"Finish, and hand back {self.value_phrase(v)}." if e else f"Return {self.value_phrase(v)}."
        if t in JUMP or t in ("break_statement", "continue_statement", "break_expression", "continue_expression", "break", "next"):
            if raw.startswith("break"):
                return "Stop the loop right now." if e else "Exit the innermost loop."
            if raw.startswith(("continue", "next")):
                return "Skip the rest and move on to the next round of the loop." if e else "Continue with the next iteration."
        if t in THROW or raw.startswith("throw "):
            self.use("error")
            v = next((c for c in n.named_children if c.type not in COMMENT), None)
            if v is None:
                return "Pass the same problem on to whoever called this." if e else "Re-raise the current exception."
            return f"Stop and report a problem: {self.phrase(v)}." if e else f"Raise {self.phrase(v)}, unwinding to the nearest matching handler."
        if t in TRY and not (t == "try_expression" and self.language in ("rust", "swift")):
            self.use("error")
            if t == "try_with_resources_statement" and (res := fld(n, "resources")) is not None:
                what = code(text(res).strip("() ;"), 80)
                return f"Open {what}, try the steps below, and close it again afterwards, whatever happens." if e else f"Try with the resource {what}; it is closed on every exit path."
            return "Try the steps below, ready to react if something goes wrong." if e else "Guarded block: exceptions raised here go to the handlers below."
        if t in CATCH:
            what = re.split(r"[:{]", re.sub(r"^\s*(except|catch|rescue)\s*", "", raw), maxsplit=1)[0].strip("() \n")
            called = ""
            if self.language in ("javascript", "jsx", "typescript", "tsx"):
                what, called = "", what.split(":")[0].strip()  # these languages catch everything; the word is only a name
            elif m := re.match(r"^(.+?)\s+(?:as\s+|=>\s*)(\w+)$", what) or (re.match(r"^(?:final\s+)?([\w.|\\ ]+?)\s+(\$?\w+)$", what) if self.language != "python" else None):
                what, called = m[1], m[2]
            elif m := re.match(r"^(\w+)\s*:\s*(\w+)$", what):  # Kotlin, Scala
                what, called = m[2], m[1]
            note = f" Here the problem is called {code(called)}." if called else ""
            return (f"If {'a problem of type ' + code(what) if what else 'any problem'} happens, do this." if e else f"Handle {code(what) if what else 'every exception'}.") + note
        if t in FINALLY:
            return "Whatever happened above, always do this at the end." if e else "Always runs, on success and on failure."
        if t == "go_statement":
            self.use("goroutine")
            job = n.named_children[0] if n.named_children else None
            what = "the function written here" if job is not None and text(job).startswith("func") else self._bare_call(job)
            return f"Start {what} on the side, and carry on at once without waiting for it." if e else f"Start {what} in a goroutine."
        if t in ("global_statement", "nonlocal_statement"):
            names = join([code(text(c)) for c in n.named_children[:5]])
            return f"From here on, {names} means the one that exists outside this function, not a new one." if e else f"Rebinds {names} of the {'module' if t.startswith('global') else 'enclosing function'}."
        if t in ("synchronized_statement", "lock_statement"):
            self.use("lock")
            return "Let only one job at a time do the steps below." if e else f"Critical section: {code(raw.split('{')[0])}."
        if t == "echo_statement" or self.language == "php" and raw.startswith("echo "):
            return f"Show {code(re.sub(r'^echo|;$', '', raw))} on the page." if e else f"Write {code(re.sub(r'^echo|;$', '', raw))} to the output."
        if self.language == "sql" and (said := _sql(text(node))):
            self.use("query")
            return said
        if t in WITH:
            self.use("context")
            head = re.split(r":\s*\n|\{", re.sub(r"^\s*(async\s+)?(with|using|defer)\s*", "", raw), maxsplit=1)[0].strip("() :")
            if raw.startswith("defer"):
                self.use("defer")
                self.concepts.pop("context", None)
                return f"Remember to run {code(head)} when this function ends." if not head.startswith("func") else "Remember to run the function written here when the surrounding one ends."
            return f"Open {code(head)}, use it below, and close it automatically afterwards." if e else f"Scoped resource {code(head)}; released on every exit path."
        if t in FUNC | {"function_signature"} or self._func_value(n):
            return self._describe_function(n, node)
        if t in CLASS or t == "type_spec":
            self.use("class")
            name = text(fld(n, "name", "type")) or "this type"
            return f"Describe a kind of thing called {code(name)}: what it knows and what it can do." if e else f"Declare {t.split('_')[0]} {code(name)}."
        if t in IMPORT:
            self.use("import")
            return self._describe_import(raw)
        compound = t in ("assignment", "assignment_statement", "infix_expression", "assignment_expression", "binary_operator") and re.match(r"^[\w.$\[\]'\"]+\s*[+\-*/]=", raw)
        if self.language == "powershell" and t == "assignment_expression" and re.match(r"^\$[\w.]+\s*[+\-*/]=", raw):
            compound = True
        if t in AUG or compound or t == "assignment_expression" and re.search(r"[+\-*/|?]=", raw.split("=")[0] + "="):
            left, right = fld(n, "left", "lhs", "target") or n.named_children[0], fld(n, "right", "rhs", "result", "value") or n.named_children[-1]
            op = self.src[left.end_byte:right.start_byte].decode("utf-8", "replace").strip()
            name, r = code(text(left)), code(raw[raw.index(op) + len(op):].rstrip(";")) if self.language == "dart" and op else self.phrase(right)
            self.use("variable")
            if op in AUG_WORDS:
                v, link = AUG_WORDS[op]
                if op in ("+=", "-="):
                    return f"{v} {r} {link} {name}, and remember the new amount in {name}." if e else f"{v} {r} {link} {name} in place."
                return f"{v} {name} {link} {r}, and remember the result."
        if t == "param_block":
            return f"The information this function accepts: {join([code(v) for v in re.findall(r'[$]\w+', raw)])}."
        if t in ASSIGN or t in ("binary_operator",) and "<-" in raw:
            return self._describe_assign(n, raw)
        if t in UPDATE and re.search(r"\+\+|--", raw):
            name = code(re.sub(r"\+\+|--|;", "", raw))
            return f"{'Increase' if '++' in raw else 'Decrease'} {name} by one."
        if t in ("await_expression", "await"):
            self.use("async")
            inner = n.named_children[0] if n.named_children else None
            return f"Do {self._bare_call(inner)} and wait for it to finish before moving on." if e else f"Await {self._bare_call(inner)}."
        if t in CALL or t in NEW:
            self.use("call")
            return self._describe_call(n)
        if t in ("pass_statement", "empty_statement"):
            return "Do nothing. A placeholder where the language needs something to be written." if e else "No-op."
        if t in ("yield_statement", "yield", "yield_expression"):
            self.use("generator")
            v = next((c for c in n.named_children if c.type not in COMMENT), None)
            if v is not None:
                return f"Hand out {'every item of ' if raw.startswith(('yield from', 'yield*')) else ''}{self.phrase(v)}, pause, and continue from here when the next one is asked for." if e else f"Yield {'from ' if raw.startswith('yield from') else ''}{self.phrase(v)}."
            return "Hand out one value, pause, and continue from here when the next one is asked for."
        if t in ("assert_statement", "assert"):
            return f"Double-check that {self.cond(n.named_children[0] if n.named_children else None)}; stop with an error if not."
        if t in ("delete_statement",) or t == "unary_expression" and raw.startswith("delete "):
            return f"Remove {code(re.sub(r'^del(ete)?\s+', '', raw).rstrip(';'))}."
        if t == "string" and (node.type == "expression_statement" or node.parent is not None and node.parent.type in ("block", "module")):
            head = _doc_head(raw)
            return f"A description of this code, written for people{f': “{head}”' if head else '.'}" if e else f"Docstring{f': “{head}”' if head else '.'}"
        if t in ("else_clause",):
            return "Otherwise, do this."
        if t.startswith("jsx_"):
            self.use("component")
            return f"Draw {self.phrase(n)}."
        if t in ("field_declaration", "public_field_definition", "field_definition", "property_signature", "field"):
            return f"Each one has {code(re.sub(r'[;,]$', '', raw), 70)}." if e else f"Field {code(raw, 70)}."
        if t in ("method_signature", "abstract_method_signature", "function_signature_item", "protocol_function_declaration"):
            return f"Promises an action called {code(text(fld(n, 'name')))}; the steps are written elsewhere." if e else f"Declares {code(raw, 80)} without a body."
        return self._config_line(raw) or f"{sentence(self.phrase(n))}"

    def is_doc(self, n: Node) -> bool:
        """A documentation text of Python, which is a statement of its own."""
        return self.language == "python" and (n.type == "string" or n.type == "expression_statement" and n.named_child_count == 1 and n.named_children[0].type == "string")

    def _is_tail(self, n: Node) -> bool:
        """True for the last expression of a function in languages that return it implicitly, also at the end of its branches."""
        if self.language not in ("rust", "ruby", "scala", "r") or n.type in BODY | COMMENT | LOOP | ASSIGN | COND | SWITCH | CASE | ELSE | ELIF or n.type in ("expression_statement", "empty_statement", "macro_definition"):
            return False
        cur, p = n, n.parent
        for _ in range(MAX_NEST):
            if p is None:
                return False
            if p.type in FUNC:
                if self.language == "ruby":
                    return self._ends(cur, p)
                return cur == fld(p, "body") and (self.language != "rust" or fld(p, "return_type") is not None)
            if p.type in BODY:
                if not self._ends(cur, p):
                    return False
            elif p.type in COND | SWITCH | CASE | ELIF:
                if self.language not in ("rust", "scala") or cur in (fld(p, "condition"), fld(p, "value") if p.type in SWITCH else None, fld(p, "pattern")):
                    return False
            elif p.type != "expression_statement" or p.parent is None or p.parent.type not in BODY:
                return False
            cur, p = p, p.parent
        return False

    def _ends(self, n: Node, p: Node) -> bool:
        """Whether n is the last thing inside p. The answer is kept, because every child asks."""
        if p.id not in self._last_kid:
            self._last_kid[p.id] = next((c.id for c in reversed(children_of(p)) if c.is_named and c.type not in COMMENT), 0)
        return self._last_kid[p.id] == n.id and not text(n)[-1:] == ";"

    def _func_value(self, n: Node) -> Node | None:
        if self.language == "r" and n.type == "binary_operator":
            v = fld(n, "rhs")
            return v if v is not None and v.type == "function_definition" else None
        if n.type in ("assignment_expression", "pair", "public_field_definition", "field_definition") and self.language in ("javascript", "jsx", "typescript", "tsx"):
            v = fld(n, "right", "value")
            for _ in range(8):  # res.set = res.header = function
                if v is None or v.type != "assignment_expression":
                    break
                v = fld(v, "right")
            return v if v is not None and v.type in _LAMBDAS else None
        d = n if n.type == "variable_declarator" else next((c for c in n.named_children if c.type == "variable_declarator"), None) if n.type in ("lexical_declaration", "variable_declaration") else None
        v = fld(d, "value") if d is not None else None
        return v if v is not None and v.type in ("arrow_function", "function_expression", "generator_function") else None

    def _describe_function(self, n: Node, node: Node) -> str:
        self.use("function")
        s = self.symbol_at(node)
        name = s.name if s else text(fld(n, "name", "left"))
        params = [p for p in (s.params if s else []) if p]
        if params:
            self.use("parameter")
        if s and s.meta.get("async") or text(n).startswith("async"):
            self.use("async")
        ctor = s and s.kind == "constructor" or name in ("__init__", "constructor", "init", "initialize", "__construct")
        ptxt = join([code(p, 40) for p in params])
        if self.easy:
            if ctor:
                return "The set-up steps that run when a new one is made" + (f". It needs {ptxt}." if params else ".")
            return f"Define a function called {code(name)}. " + (f"It needs {ptxt} to do its work." if params else "" if self.language in ("bash", "powershell") else "It needs no extra information.")
        ret = re.search(r"->\s*([^:{]+)|(?!)()" if self.language == "python" else r"->\s*([^:{]+)|\)\s*:\s*([^={]+)", s.signature if s else "")
        rtxt = f", returning {code((ret[1] or ret[2]).strip(), 40)}" if ret else ""
        return f"{'Constructor' if ctor else 'Define ' + code(name)}" + (f" taking {ptxt}" if params else " with no parameters") + rtxt + "."

    def _describe_import(self, raw: str) -> str:
        parsed = parse_source(self.language, (("<?php " if self.language == "php" else "") + raw).encode())
        if parsed.imports:
            i = parsed.imports[0]
            names = [n for n in i.names if n not in ("*", "default")] or [k for k in i.aliases if k != i.module]
            src = code(i.module)
            local = i.module.startswith((".", "@/", "crate", "~/"))
            where = "another file in this project" if local else "a library or another part of the project"
            if self.easy:
                return f"Bring in {join([code(n) for n in names[:6]])} from {src}, {where}, so it can be used here." if names else f"Make {src} available in this file."
            return f"Import {join([code(n) for n in names[:8]]) or 'the module'} from {src}."
        return f"Bring in code from elsewhere: {code(raw)}."

    def _describe_assign(self, n: Node, raw: str) -> str:
        self.use("variable")
        if self.language == "go" and n.type in ("var_declaration", "const_declaration"):
            box = next((c for c in n.named_children if c.type == "var_spec_list"), n)
            specs = [c for c in box.named_children if c.type in ("var_spec", "const_spec")]
            if len(specs) > 1:
                names = [text(fld(c, "name")) for c in specs[:6]]
                return f"Prepare {len(specs)} values: {join([code(x) for x in names])}{' and more' if len(specs) > 6 else ''}." if self.easy else f"Declares {join([code(x) for x in names])}{' and more' if len(specs) > 6 else ''}."
            if specs and fld(specs[0], "value") is None:
                kind = fld(specs[0], "type")
                return f"Make a place to keep a value, called {code(text(fld(specs[0], 'name')))}{f', of the type {code(text(kind))}' if kind is not None else ''}. It starts out empty or zero." if self.easy else f"Declares {code(text(specs[0]))} with its zero value."
        target, hop = n, True
        while hop is not None:
            hop = next((c for c in target.named_children if c.type in ("variable_declarator", "init_declarator", "variable_declaration", "initialized_variable_definition",
                        "var_spec", "const_spec", "assignment_statement", "variable_assignment")), None)
            target = hop or target
        left = fld(target, "left", "name", "pattern", "lhs", "target", "declarator")
        right = fld(target, "right", "value", "rhs", "result")
        if (left is None or right is None) and target.named_child_count >= 2 and "=" in raw:
            left, right = left or target.named_children[0], right or target.named_children[-1]
        if self.language == "kotlin" and n.type == "property_declaration" and "=" in raw:
            left = left or next((c for c in n.named_children if c.type == "variable_declaration"), None)
            right = right or n.named_children[-1]
        if left is None and target.named_child_count >= 2 and "=" in text(target):
            left, right = target.named_children[0], target.named_children[-1]
        if left is None:
            return f"Set up {code(raw)}."
        name = text(left)
        if right is None or right == left:
            return f"Make a place to keep a value, called {code(name)}." if self.easy else f"Declare {code(name)}."
        val = self.unwrap(right)
        rtext = text(val)
        if m := re.match(r"^\[\s*(\w+)\s*,\s*(set\w+)\s*\]$", name):
            if "useState" in rtext:
                self.use("state")
                init = re.search(r"\((.*)\)$", rtext, re.S)
                return f"Remember a value called {code(m[1])} for this screen, starting as {code(init[1] or 'empty') if init else 'empty'}. Calling {code(m[2])} changes it and redraws the screen."
        if name.startswith(("{", "[", "(")) or "," in name and not name.startswith("*"):
            names = [x for x in re.findall(r"[\w$.]*[\w$]", name) if x != "_"][:5]
            skipped = ", ignoring the rest" if re.search(r"(^|[\s,(\[])_(?=$|[\s,)\]])", name) else ""
            if not names:
                return f"Do this and ignore what comes back: {self.phrase(val)}."
            many = f"split it into {join([code(x) for x in names])}" if len(names) > 1 else f"keep one part of it as {code(names[0])}"
            return f"Take {self.phrase(val)} and {many}{skipped}." if self.easy else f"Destructure {self.phrase(val)} into {join([code(x) for x in names])}{skipped}."
        own = re.match(r"^(?:self|this|\$this|@)[.>-]*(\w+)$", name)
        p = self.phrase(val)
        if own:
            return f"Store {p} on this object under the name {code(own[1])}, so its other methods can use it." if self.easy else f"Set instance field {code(own[1])} to {p}."
        if name.isupper() and len(name) > 2:
            return f"Set {code(name)} to {p}. Capital letters mean it is not supposed to change."
        zeroish = rtext in ("0", "0.0", "[]", "{}", '""', "''")
        if re.search(r"[.\[*]|->", name):
            return f"Set {code(name)} to {p}."
        if self.easy and re.search("^(null|none|nil|undefined|true|false)$|null_literal|boolean|string|template|number|integer|float|list|array|object|dictionary|jsx", val.type) and val.type not in CALL | NEW and not zeroish:
            return f"Remember {p} under the name {code(name)}."
        if self.easy:
            return f"Make a variable called {code(name)} and start it at {p}." if zeroish else f"Work out {p}, and remember it as {code(name)}." if val.type in CALL | NEW or " " in p.strip("`") and not p.startswith("`") else f"Remember {p} under the name {code(name)}."
        return f"Initialise {code(name)} to {p}." if zeroish else f"Bind {code(name)} to {p}."

    def _bare_call(self, n: Node | None) -> str:
        if n is None:
            return "this"
        if n.type in CALL | NEW:
            raw, _, args = self.call_parts(n)
            return self._short_callee(raw) + (f" with {join([self._arg(a, 1) for a in args[:3]])}" if args else "")
        return self.phrase(n)

    def _macro(self, n: Node) -> str:
        """Rust macros: the inside is not split into arguments, so it is shown as written."""
        self.use("macro")
        name, inside = text(fld(n, "macro")), text(next((c for c in n.named_children if c.type == "token_tree"), None))[1:-1].strip()
        e = self.easy
        if m := re.fullmatch(r"(?:debug_)?assert(_eq|_ne)?", name):
            asks = f"the two values {code(inside)} are {'equal' if m[1] == '_eq' else 'different'}" if m[1] else f"{code(inside)} holds"
            return f"Double-check that {asks}; stop with an error if not."
        if name in ("panic", "unreachable", "todo", "unimplemented"):
            return f"Stop the program with the message {code(inside)}." if inside else "Stop the program: this place is not meant to be reached."
        if name in ("println", "eprintln", "print", "eprint"):
            return f"Show {code(inside)} on the screen." if e else f"Write {code(inside)} to the {'error ' if name[0] == 'e' else ''}output."
        if name in ("write", "writeln"):
            return f"Write {code(inside)}."
        return f"Run the macro {code(name + '!')} with {code(inside)}." if inside else f"Run the macro {code(name + '!')}."

    def _short_callee(self, raw: str) -> str:
        """A long chain of calls keeps its steps and loses what is inside the brackets."""
        for _ in range(6):
            if len(raw) <= 60 or "(" not in raw or len(raw) > 5000:
                break
            raw, before = re.sub(r"\((?!…\))[^()]+\)", "(…)", raw), raw
            if raw == before:
                break
        return code(raw, 80)

    def _describe_call(self, n: Node) -> str:
        if n.type == "macro_invocation" and self.language == "rust":
            return self._macro(n)
        raw, name, args = self.call_parts(n)
        if not self.easy and self.language == "rust" and n.type == "macro_invocation":
            return self._macro(n)
        given = [self._arg(a, 0) for a in args[:3]]
        if name in ("print", "println", "log", "puts", "printf", "WriteLine", "echo", "Println", "Printf", "print_r"):
            return f"Show {join(given)} on the screen." if self.easy else f"Write {join(given) or 'a blank line'} to output."
        if name in ("append", "push", "add", "push_back", "Add") and args and (recv := re.sub(r"(\.|->|::)?" + name + "$", "", raw)):
            return f"Put {given[0]} into {code(recv)}." if self.easy else f"Add {given[0]} to {code(recv)}."
        if m := re.match(r"^set([A-Z]\w*)$", name):
            if raw == name and name in self.setters():
                self.use("state")
                return f"Change the remembered value {code(self.setters()[name])} to {given[0] if given else 'nothing'}, and redraw the screen."
        if name.lower() in _VERBS and args and (path := re.match(r"^['\"`](/[^'\"`]*)['\"`]$", text(args[0])[:300])) and args[-1].type in _LAMBDAS and self.language in ("javascript", "jsx", "typescript", "tsx"):
            self.use("endpoint")
            return f"Answer {name.upper()} requests to {code(path[1])} with the function written here: it runs each time such a request arrives." if self.easy else f"Registers an inline handler for {name.upper()} {code(path[1])}."
        if name == "useEffect":
            self.use("effect", "lambda")
            deps = text(args[-1]) if len(args) > 1 else ""
            when = "after the first draw" if deps == "[]" else f"whenever {code(deps.strip('[]'))} changes" if deps else "after every draw"
            return f"Run the small function below {when}." if self.easy else f"Effect: runs {when}; the function it returns, if any, cleans up."
        if self.language == "ruby" and name == "each" and (m := re.search(r"(?:do|\{)\s*\|([^|]+)\|", text(n))):
            self.use("loop")
            who = code(re.sub(r"\.each$", "", raw.split("(")[0]))
            return f"Go through {who} one at a time. Each time round, the current one is called {code(m[1])}, and the indented steps below are done with it." if self.easy else f"Iterate over {who}, yielding {code(m[1])} to the block."
        note = self.purpose_of(name)
        extra = f" {sentence(note)}" if note else ""
        with_ = f" with {join(given)}" + (" and more" if len(args) > 3 else "") if given else ""
        if not self.easy and n.end_byte - n.start_byte <= 400 and not any(a.type in _LAMBDAS for a in args):
            return f"Call {code(text(n), 90)}.{extra}"
        return f"Run {self._short_callee(raw)}{with_}.{extra}" if self.easy else f"Call {self._short_callee(raw)}{with_}.{extra}"

    def _config_line(self, raw: str) -> str:
        first = raw.strip().split("\n", 1)[0]
        lid = self.language
        if lid == "dockerfile":
            verbs = {"FROM": "Start from the ready-made image {0}", "WORKDIR": "Work inside the folder {0} from here on", "COPY": "Copy files into the image: {0}",
                     "ADD": "Add files to the image: {0}", "RUN": "While building, run {0}", "CMD": "When the container starts, run {0}", "ENTRYPOINT": "The container always runs {0}",
                     "ENV": "Set the environment setting {0}", "EXPOSE": "The program inside listens on port {0}", "USER": "Run as the user {0}, not as administrator",
                     "ARG": "Accept a build-time setting {0}", "HEALTHCHECK": "Check that the container is healthy with {0}", "VOLUME": "Keep the data in {0} outside the container"}
            k, _, rest = first.partition(" ")
            return sentence(verbs[k.upper()].format(code(rest))) if k.upper() in verbs else ""
        if lid in ("json", "yaml", "toml", "env", "ini"):
            m = re.match(r"^[\s\-]*[\"']?([\w.@/\- ]+?)[\"']?\s*[:=]\s*(.*)$", first)
            if m:
                val = m[2].strip().rstrip(",")
                return f"The setting {code(m[1])} is {code(val)}." if val and val not in ("{", "[", "|", ">") else f"A group of settings called {code(m[1])}."
        return ""

    # ---- selection --------------------------------------------------------
    def statements(self, root: Node, start: int, end: int) -> list[Node]:
        """The outermost statements that begin inside the selected lines."""
        out: list[Node] = []

        def visit(n: Node, level: int = 0) -> None:
            if level > MAX_NEST:
                self.too_deep = True
                return
            for c in children_of(n):
                if not c.is_named:
                    continue
                a, b = first_line(c), last_line(c)
                if b < start or a > end:
                    continue
                stmt = n.type in BODY or n is root or c.type in ELSE | ELIF | CATCH | FINALLY | CASE
                if a >= start and stmt and c.type not in ("identifier", "decorator"):
                    if self.language == "dart" and c.type == "function_body":
                        if not any(o.type in ("function_signature", "method_signature") for o in out[-1:]):
                            visit(c, level + 1)
                    elif c.type in ("statement_list", "statements", "block", "body_statement", "function_body", "script_block_body", "body", "document", "stream",
                                  "block_node", "block_mapping", "object", "config_file", "section"):
                        visit(c, level + 1)
                    else:
                        out.append(c)
                else:
                    visit(c, level + 1)

        visit(root)
        return [n for n in out if not (n.type == "function_body" and any(o.type in ("function_signature", "method_signature") for o in out))] if self.language == "dart" else out

    def walk_lines(self, nodes: list[Node], end: int, depth: int = 0) -> list[dict]:
        rows: list[dict] = []
        if depth > MAX_NEST:
            self.too_deep = True
            return rows
        joined: set[int] = set()
        for at, node in enumerate(nodes):
            if node.id in joined:
                continue
            n = self.unwrap(node)
            a = first_line(node)
            if a > end or len(rows) > 160:
                break
            if n.type in COMMENT and n.type != "php_tag":
                if rows and a <= rows[-1]["end"]:  # a remark at the end of a line that is already explained
                    said = re.sub(r"\s+", " ", _clean_comment(text(n))).strip()
                    if len(said) > 7 and not TOOL_NOTE.match(said):
                        rows[-1]["text"] = f"{sentence(rows[-1]['text'])} The author adds: “{said[:200]}”"
                    continue
                run = [n]
                for nxt in nodes[at + 1:]:
                    if nxt.type not in COMMENT or first_line(nxt) != last_line(run[-1]) + 1 or first_line(nxt) > end:
                        break
                    run.append(nxt)
                joined |= {x.id for x in run}
                rows.append({"start": a, "end": min(last_line(run[-1]), max(a, end)), "text": self._comment("\n".join(text(x) for x in run)), "depth": depth})
                continue
            if rows and rows[-1]["start"] == a and len(rows[-1]["text"]) > MAX_ROW:  # minified code: thousands of statements on one line
                self.too_long = True
                break
            for d in node.named_children if node.type == "decorated_definition" else []:
                if d.type == "decorator":
                    self.use("decorator")
                    rows.append({"start": first_line(d), "end": last_line(d), "text": self._decorator(text(d)), "depth": depth})
                    a = last_line(d) + 1
            nested = self._nested(n)
            if nested:  # Python keeps a comment directly below "def" or "if" outside the block
                nested = [c for c in n.named_children if c.type in COMMENT and a < first_line(c) < first_line(nested[0])] + nested
            head_end = min((first_line(x) for x in nested), default=last_line(node) + 1) - 1
            row = {"start": a, "end": max(a, min(head_end, last_line(node), end)), "text": self.describe(node), "depth": depth}
            if n.type in LOOP | TRY | FUNC and first_line(n) == last_line(n):
                row["text"] = self._in_one_line(n, row["text"])
            if self.level == "learner" and not (n.type in LOOP | TRY | FUNC and first_line(n) == last_line(n)):
                row["text"] = self.teach(node, row["text"])
            elif more := self.deepen(node):
                row["text"] = f"{sentence(row['text'])} {more}"
            for c in self.concepts:
                self.first.setdefault(c, a)
            if rows and rows[-1]["start"] == row["start"]:
                rows[-1]["text"] += " " + row["text"]
            else:
                rows.append(row)
            if nested:
                rows += [r for r in self.walk_lines(nested, end, depth + 1) if r["start"] > a or r["end"] > row["end"]]
        return rows

    def _nested(self, n: Node, level: int = 0) -> list[Node]:
        if n.type in ("function_signature", "method_signature") and self.language == "dart":
            sib = n.next_named_sibling
            return self._flatten(sib) if sib is not None and sib.type == "function_body" else []
        fv = self._func_value(n)
        if fv is not None:
            b = fld(fv, "body")
            return self._flatten(b) if b is not None and b.type in BODY else []
        if n.type in BODY and n.type not in ELSE and self._alternative(n):
            return self._flatten(n)
        if n.type in LOOP | COND | FUNC | CLASS | WITH | TRY | CATCH | FINALLY | ELSE | ELIF | SWITCH | CASE | {"type_spec"}:
            out = [c for c in self.body_of(n) if first_line(c) > first_line(n)]
            for c in n.named_children:
                if c.type in ELSE | ELIF | CATCH | FINALLY | CASE and c not in out:
                    out.append(c)
            alt = fld(n, "alternative")
            if alt is not None and alt not in out:
                out.append(alt)
            return sorted(out, key=lambda c: c.start_byte)
        if n.type in CALL and "\n" in text(n):  # callbacks spanning lines
            _, _, args = self.call_parts(n)
            for a in args:
                if a.type in ("arrow_function", "function_expression", "lambda", "lambda_literal", "func_literal"):
                    b = fld(a, "body")
                    if b is not None and b.type in BODY:
                        return self._flatten(b)
            blk = next((c for c in n.named_children if c.type in ("do_block", "block")), None)
            if blk is not None:
                return self.body_of(blk) or self._flatten(blk)
        if n.type in ASSIGN | RETURN | {"await_expression"}:
            for c in n.named_children:
                if (got := self._nested(self.unwrap(c), level + 1) if level < MAX_NEST else []) and c.type not in BODY:
                    return got
        return []

    def _decorator(self, raw: str) -> str:
        m = re.match(r"@([\w.]+)\.(get|post|put|patch|delete)\(\s*[\"']([^\"']*)", raw)
        if m:
            self.use("endpoint")
            return f"Connect the function below to web requests: it runs when someone sends a {m[2].upper()} request to {code(m[3] or '/')}." if self.easy else f"Registers the handler for {m[2].upper()} {code(m[3] or '/')} on {code(m[1])}."
        return f"Give the function below an extra ability: {code(raw)}." if self.easy else f"Decorated with {code(raw)}."




_PATHLIKE = re.compile(r"(?i)(dir|path|root|folder|base|here|home|repo|parent)\b")


def _walk(n: Node, start: int, end: int, ex: Explainer, above: Node | None):  # noqa: ANN202
    """Every named node that touches the lines, with its parent and how many loops surround it."""
    stack, budget = [(n, above, 0, 0, (), 0, False)], MAX_FACT_NODES
    while stack:
        x, parent, loops, level, when, inner, typed = stack.pop()
        if first_line(x) > end or last_line(x) < start:
            continue
        budget -= 1
        if budget < 0:
            ex.too_long = True
            return
        loops += x.type in LOOP
        typed = typed or x.type in ("type", "type_annotation", "generic_type", "type_arguments")
        yield x, parent, loops, when, inner, typed
        if level >= MAX_DEPTH:
            ex.too_deep = True
            continue
        inner += x.type in FUNC or x.type in _LAMBDAS
        asks = x.type in COND | ELIF | CASE | CATCH
        question, other = (fld(x, "condition"), fld(x, "alternative")) if asks else (None, None)
        for c in reversed(children_of(x)):
            if c.is_named:
                path = when if not asks or c == question else (*when, (x, c != other and c.type not in ELSE | ELIF)) if len(when) < 4 else when
                stack.append((c, x, loops, level + 1, path, inner, typed))


def _when(ex: Explainer, path: tuple) -> str:
    """The questions that must have been answered to get to a place, innermost last."""
    said = []
    for n, yes in path:
        if n.type in CATCH:
            said.append("a problem happened")
        elif n.type in CASE:
            head = re.split(r"=>|:|->|\n|\bthen\b", re.sub(r"^\s*(case|when)\b", "", text(n)[:300]), maxsplit=1)[0].strip()
            said.append("no other case matched" if head in ("default", "_", "else", "") else f"it matches {code(head, 40)}")
        else:
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            said.append(ex.cond(c, yes=yes != n.type.startswith("unless")))
    return " and ".join(said[-2:]) if len(said) < 3 else f"several conditions hold, the last one being that {said[-1]}"


def _note(ex: Explainer, n: Node, t: str, raw: str, loops: int, ln: int, edge) -> None:  # noqa: ANN001
    """Traps and rules of the language that this piece of syntax brings with it."""
    lang, expert = ex.language, ex.level in ("advanced", "deep")
    js = lang in ("javascript", "jsx", "typescript", "tsx")
    if idea := _IDEAS.get(t):
        if not (idea == "ownership" and lang != "rust" or idea == "switch" and lang not in ("python", "rust") or t == "reference_type" and lang == "cpp"):
            ex.use(idea)
            ex.first.setdefault(idea, ln)
    if t == "try_expression" and lang == "rust":
        ex.use("propagate")
    if t in ("default_parameter", "typed_default_parameter") and lang == "python" and re.search(r"=\s*(\[|\{|list\(|dict\(|set\()", raw):
        made = raw.split("=", 1)[1].strip()
        edge(ln, f"The default {code(made, 24)} is created only once and then shared: what one call puts into it is still there in the next call.")
    elif t == "go_statement":
        edge(ln, "This runs at the same time as the rest (a goroutine). The function does not wait for it here.")
    elif t == "binary_expression" and js and expert and re.search(r"[^=!]==[^=]|!=[^=]", raw) and "null" not in raw:
        edge(ln, "`==` converts types before comparing, so `\"1\" == 1` is true. `===` does not.")
    elif t in ("await", "await_expression") and loops and expert:
        edge(ln, "Each round waits for the previous one to finish; the jobs are not run together.")
    elif t in CATCH and (body := [c for c in ex.body_of(n) if c.type not in COMMENT]) is not None and (not body or all(c.type in ("pass_statement", "empty_statement") for c in body)):
        edge(ln, "The problem caught here is ignored without a trace.")
    elif t in ("lambda", "func_literal", "function_definition") and loops and lang == "python" and ex.level == "deep":
        edge(ln, "A function made inside a loop sees the loop variable's latest value when it runs, not the value from the round that made it.")
    elif t in ("try_with_resources_statement", "resource_specification"):
        edge(ln, "What is opened in the brackets after `try` is closed automatically, in reverse order, even when the block fails.")
    elif t in CALL and raw:
        full, name, args = ex.call_parts(n)
        if lang == "rust" and name in ("unwrap", "expect") and "." in full:
            edge(ln, f"{code(raw, 40)} stops the program if there is no value.")
        elif name in ("eval", "exec") and full == name and lang in ("python", "php", "ruby", "javascript", "jsx", "typescript", "tsx"):
            edge(ln, f"{code(name)} runs text as program code. That is dangerous if any of it comes from outside.")
        elif name in ("execute", "query", "raw", "executemany") and args and ("interpolation" in str(args[0])[:3000] or "template_substitution" in str(args[0])[:3000]):
            edge(ln, "A value is pasted into the text of the database command. If it comes from outside, someone can change the command (SQL injection).")
        elif name == "useEffect" and js:
            ex.use("effect")
        elif name == "forEach" and js and expert and args and text(args[0]).startswith("async"):
            edge(ln, "`forEach` does not wait for the async function it is given.")
        elif name == "compile" and re.search(r"\bre\.|regexp|Pattern", full, re.I) or full in ("re.match", "re.search", "re.sub", "re.findall", "re.split", "re.fullmatch"):
            ex.use("regex")
        elif name in ("append", "add", "update", "pop", "push", "sort", "extend", "clear", "remove", "splice", "unshift") and expert and ex.given and (m := re.match(rf"^(\w+)\.{name}$", full)) and m[1] in ex.given:
            edge(ln, f"{code(full)} changes {code(m[1])} itself, so whoever passed it in sees the change.")
    elif t in ("assignment_expression", "attribute", "jsx_attribute") and re.match(r"[\w.]*(innerHTML\s*=|dangerouslySetInnerHTML)", raw):
        edge(ln, "The text is inserted as page code. If it comes from users, it can contain a script (cross-site scripting).")
    elif lang == "go" and t in ("short_var_declaration", "assignment_statement") and re.match(r"^(\w+\s*,\s*)?_\s*:?=", raw) and "range" not in raw and "(" in raw:
        edge(ln, "One of the results is thrown away with `_`. If it is an error, nobody will notice it.")


def _can_end(ex: Explainer, loop: Node, asked: Node | None) -> bool:
    """Whether something in a loop can end it: a way out, a call in its question, or a new value for a name in the question."""
    body = "\n".join(text(b)[:20_000] for b in ex.body_of(loop))
    question = text(asked)[:500] if asked is not None else ""
    if re.search(r"\b(break|return|raise|throw|exit|panic|yield)\b|\?[;\n]|<-", body) or re.search(r"\(\s*[^()]*\)|<-|\+\+|--|:=", question.strip("()")):
        return True
    names = set(re.findall(r"[A-Za-z_]\w*", question)) - SKIP_READS
    return any(re.search(rf"(?<!\w){re.escape(x)}(?:[\w.\[\]>\-]*)\s*(?:[+\-*/|&%]?=(?!=)|:=|\+\+|--|\.(?:pop|next|remove|shift|clear|read\w*|discard)\b)|(?:\+\+|--){re.escape(x)}\b|\(\s*&(?:mut )?{re.escape(x)}\b", body) for x in names)


def _handled_below(ex: Explainer, n: Node) -> bool:
    """Whether a later line asks if the answer of a call is missing."""
    m = re.match(r"\s*(?:(?:const|let|var|final|val)\s+)?(?:\w[\w<>]*\s+)?([A-Za-z_]\w*)\s*:?=(?!=)", ex.lines[first_line(n) - 1])
    if not m:
        return False
    rx = re.compile(rf"\b{m[1]}\s*(?:===?|is|!==?|is not)\s*(?:None|null|nil|undefined)|(?:if|while|and|or|not)\s*\(?\s*(?:not\s+|!)?{m[1]}\s*(?:[:)&|]|and|or|$)|{m[1]}\?\.")
    return any(rx.search(line) for line in ex.lines[first_line(n): first_line(n) + 8])


def _facts(ex: Explainer, nodes: list[Node], start: int, end: int, base: int = 0) -> dict:
    """Reads, writes, returns, raises, effects and risks visible in the selection.

    ``base`` is 1 when the selection is one function: a ``return`` of a function inside it is not its own.
    """
    reads, writes, exits, raises, effects, edges, yields = {}, {}, [], [], [], [], []
    count = {"branches": 0, "loops": 0, "awaits": 0, "guarded": 0}

    def leave(n: Node, v: Node, path: tuple) -> None:
        if len(exits) < 12:
            exits.append({"line": first_line(n), "text": ex.value_phrase(v), "raw": text(v)[:200], "when": _when(ex, path)})
    depth_max, calls, repeated = 0, [], []
    lvl = ex.level

    def edge(line: int, txt: str) -> None:
        if len(edges) < 8 and all(e["text"] != txt for e in edges):
            edges.append({"line": line, "text": txt})

    above = nodes[0].parent if nodes else None  # asked once: finding a parent takes long in a wide tree
    for node in nodes:
        for n, p, inside, path, inner, typed in _walk(node, start, end, ex, above):
            t, ln = n.type, first_line(n)
            depth_max = max(depth_max, inside)
            raw = text(n) if n.end_byte - n.start_byte < 400 else ""
            own = inner <= base
            if own:
                count["branches"] += t in COND | ELIF | CASE
                count["loops"] += t in LOOP
                count["guarded"] += t in TRY | CATCH
                count["awaits"] += t in ("await", "await_expression")
            _note(ex, n, t, raw, inside, ln, edge)
            if own and t in ("yield", "yield_expression", "yield_statement") and n.named_children:
                yields.append(ex.phrase(n.named_children[0]))
            if t in ASSIGN | AUG:
                left = fld(n, "left", "name", "pattern", "lhs", "target")
                if left is not None:
                    for w in re.findall(r"[$@\w.]+", text(left))[:4]:
                        writes.setdefault(w)
            if t in LOOP:
                style, item, coll = ex._loop_parts(n)
                if item is not None:
                    writes.setdefault(text(item))
                if style == "each" and coll is not None:
                    edge(ln, f"If {code(text(coll), 40)} is empty, the loop body never runs.")
                elif style in ("while", "forever") and not _can_end(ex, n, coll):
                    edge(ln, "Nothing inside that can be seen here ends this loop.")
            if (t in RETURN or t in JUMP and text(n).startswith("return")) and n.named_children:
                if own and (v := ex._returned(n)) is not None:
                    leave(n, v, path)
            elif own and ex._is_tail(n):
                leave(n, n, path)
            elif t in ("arrow_function", "arrow_expression_clause", "function_definition") and n.type != "function_definition" and (b := fld(n, "body") or (n.named_children[-1] if n.named_children else None)) is not None \
                    and b.type not in BODY and n in (ex._func_value(ex.unwrap(node)), fld(ex.unwrap(node), "body")):
                leave(b, b, path)
            elif ex.language in ("scala", "kotlin") and t in FUNC and (b := fld(n, "body") or next((c for c in n.named_children if c.type == "function_body"), None)) is not None and text(b).lstrip("= ")[:1] != "{" and b.type != "block":
                leave(b, b.named_children[-1] if b.type == "function_body" and b.named_children else b, path)
            if t in THROW and n.named_children:
                raises.append(code(re.split(r"\(", re.sub(r"^new\s+", "", text(n.named_children[0])))[0], 40))
            if t in ("binary_operator", "binary_expression", "multiplicative_expression", "binary") and re.search(r"[^/]/[^/]", raw):
                right = fld(n, "right")
                if right is not None and not NUMBER.match(text(right)) and "string" not in right.type and not re.search(r"\bPath\b|\.path", raw) and not (ex.language == "python" and _PATHLIKE.search(raw)):
                    if n.child_by_field_name("operator") is None or text(n.child_by_field_name("operator")) == "/":
                        edge(ln, f"Dividing by {code(text(right), 30)} fails, or gives infinity, when it is zero.")
            if t in ("subscript", "subscript_expression", "index_expression") and raw and not typed and ":" not in raw and not (p is not None and p.type in ASSIGN and fld(p, "left") == n) and not raw.startswith(("dict[", "list[", "Mapped[", "Optional[")):
                obj = n.named_children[0] if n.named_children else None
                if obj is not None and text(obj)[:1].islower() and p is not None and p.type not in ("type", "generic_type"):
                    edge(ln, f"{code(raw, 40)} fails or is empty when that entry does not exist.")
            if t in CATCH and ex.language not in ("javascript", "jsx", "typescript", "tsx") and re.match(r"(except\s*:|except\s+Exception\b|catch\s*\{|catch\s*\((\w+|Exception \w+)\))", raw or text(n)[:60]):
                edge(ln, "This catches every kind of problem, so unrelated bugs can be hidden here.")
            if t in CALL and raw:
                r, name, args = ex.call_parts(n)
                receiver = r[: -len(name)].rstrip(".:->?").strip() if r.endswith(name) else "?"
                if p is None or p.type not in THROW:  # making the error is not a step that can fail
                    calls.append((receiver, name, len(args), own, r))
                if own and inside and SLOW.search(r) and r not in repeated:
                    repeated.append(r)
                low = r.lower()
                if name in ("fetch",) or re.search(r"(axios|requests|httpx)\.", low):
                    effects.append(f"Sends a network request ({code(r)})")
                    edge(ln, "The network can fail or be slow, and the server can reply with an error.")
                elif name in ("commit", "save", "insert", "delete", "execute", "flush", "create", "update") and re.search(r"db|session|repo|conn|cursor|model|prisma|store|objects|collection", low):
                    effects.append(f"Reads or changes stored data ({code(r)})")
                elif name in ("print", "println", "log", "puts", "echo", "WriteLine", "Println"):
                    effects.append("Writes to the output")
                elif name in ("open", "readFile", "writeFile", "readFileSync", "writeFileSync"):
                    effects.append(f"Uses a file ({code(r)})")
                    edge(ln, "The file may be missing or not readable.")
                elif name in ("int", "float", "parseInt", "Number") and args:
                    edge(ln, f"{code(raw, 40)} fails, or gives a non-number, if the text is not a number.")
                elif (name in ("first", "find", "one_or_none", "scalar_one_or_none", "querySelector") or name == "get" and re.search(r"db|session", low)) and not _handled_below(ex, n):
                    edge(ln, f"{code(r, 40)} can come back with nothing; check what happens next in that case.")
            if t in ("identifier", "variable_name", "simple_identifier") and raw and raw not in SKIP_READS and p is not None:
                called = p.type in CALL and fld(p, "function", "name", "method") == n or p.type not in CALL and n in (fld(p, "name"), fld(p, "alias"), fld(p, "key"))  # a definition, not a use
                in_type = any(a is not None and a.type in ("type", "type_annotation", "typed_parameter") for a in (p, p.parent)) or p.type == "keyword_argument" and p.named_children[0] == n
                attr = in_type or p.type in ("attribute", "member_expression", "keyword_argument") and p.named_children[0] != n or p.type.startswith("jsx_")
                if not called and not attr and p.type not in ("dotted_name", "import_specifier", "parameters", "formal_parameters"):
                    reads.setdefault(raw)
    if depth_max >= 2 and lvl in ("advanced", "deep"):
        edge(start, f"Loops are nested {depth_max} deep, so the work grows with the product of their sizes.")
    writes_top = [w for w in writes if w]
    inputs = [r for r in reads if r not in {w.split(".")[0] for w in writes_top}]
    exits = list({(e["text"], e["when"]): e for e in exits}.values())
    return {"reads": inputs[:8], "writes": writes_top[:8], "exits": exits, "yields": list(dict.fromkeys(yields)), **count, "returns": list(dict.fromkeys(e["text"] for e in exits))[:4], "raises": list(dict.fromkeys(raises))[:5],
            "effects": list(dict.fromkeys(effects))[:6], "edges": edges, "loop_depth": depth_max, "calls": calls, "repeated": repeated}


def symbol_summary(s, language: str = "") -> tuple[str, str]:
    """(summary, provenance) for a symbol: its own documentation, else a reading of its name."""
    if s.doc:
        parts = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"(?<=[.!?])(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\betc\.)(?<!\bvs\.)\s|\n\s*\n|\n(?=[:@\-*])", s.doc.strip())[:4]]
        head = next((x for x in parts if re.search(r"[^\W\d_]{2}", x) and x[0] not in "@:"), "")
        head = re.sub(r":\w+(?::\w+)*:`~?\.?([^`]*)`", r"`\1`", head.replace("``", "`"))  # Sphinx: :class:`Flask`
        head = re.sub(r"\{@(?:link|code)\s+([^}]*)\}", r"`\1`", re.sub(r"</?\w+>", "", head))  # Javadoc
        if head:
            return (sentence(head) if len(head) <= 220 else head[:219].rsplit(" ", 1)[0] + "…"), "documentation"
    if s.kind in FUNCTION_KINDS:
        if s.kind == "constructor":
            return "Sets up a new instance.", "structure"
        if language in ("tsx", "jsx") and s.name[:1].isupper():
            return f"Draws the {words(s.name)} part of the screen.", "name"
        if s.name.startswith("use") and s.name[3:4].isupper():
            return f"React hook for {words(s.name[3:])}.", "name"
        if fixed := naming.special(s.name):
            return f"{fixed}.", "structure"
        read = naming.read(s.name)
        return (sentence(read), "name") if read else ("", "none")
    if s.meta.get("model"):
        n = len(s.meta.get("fields", []))
        return f"Data model stored in {code(s.meta.get('table') or s.name)}" + (f" with {n} fields." if n else "."), "structure"
    return "", "none"


_MARKUP_ROLE = {"html": "It describes what a page contains. The browser draws it from top to bottom.", "css": "It decides how parts of a page look. The browser applies it; nothing here runs step by step.",
                "scss": "It decides how parts of a page look. A tool turns it into CSS first.", "markdown": "Text for people to read. The signs in it only control the layout."}


def _sql(raw: str) -> str:
    """The parts of a database question, in the order that makes sense to a reader."""
    s = re.sub(r"--[^\n]*", " ", raw[:3000])
    s = re.sub(r"\s+", " ", s).strip().rstrip(";")
    part = lambda word, stop: m[1].strip() if (m := re.search(rf"(?i)\b{word}\s+(.+?)(?=\s+(?:{stop})\b|$)", s)) else ""  # noqa: E731
    if re.match(r"(?i)select\b", s) and len(re.findall(r"(?i)\bselect\b", s)) == 1:
        rest = "from|where|group by|having|order by|limit|offset|union|for update"
        what, table, keep = part("select", rest), part("from", rest), part("where", rest)
        said = f"Ask the database for {'every column' if what == '*' else code(what)}" + (f" from {code(table)}" if table else "")
        said += f", only where {code(keep, 90)}" if keep else ""
        for word, lead in (("group by", "taken together per"), ("order by", "sorted by"), ("limit", "at most this many:")):
            said += f", {lead} {code(v)}" if (v := part(word, rest)) else ""
        return said + "."
    if m := re.match(r"(?i)insert\s+into\s+([\w.\"`]+)", s):
        return f"Add new rows to {code(m[1])}."
    if m := re.match(r"(?i)update\s+([\w.\"`]+)\s+set\s+(.+?)(?:\s+where\s+(.+))?$", s):
        return f"Change rows of {code(m[1])}: {code(m[2])}" + (f", only where {code(m[3])}." if m[3] else ". There is no condition, so every row changes.")
    if m := re.match(r"(?i)delete\s+from\s+([\w.\"`]+)(?:\s+where\s+(.+))?$", s):
        return f"Delete rows of {code(m[1])}" + (f", only where {code(m[2])}." if m[2] else ". There is no condition, so every row is deleted.")
    if m := re.match(r"(?i)create\s+(?:\w+\s+)?(table|view|index)\s+(?:if\s+not\s+exists\s+)?([\w.\"`]+)", s):
        return {"table": f"Create a table called {code(m[2])}: a place for records that all have the same columns.", "view": f"Save a question to the database under the name {code(m[2])}, so it can be read like a table.",
                "index": f"Create an index called {code(m[2])}, which makes searching faster."}[m[1].lower()]
    if m := re.match(r"(?i)drop\s+(\w+)\s+(?:if\s+exists\s+)?([\w.\"`]+)", s):
        return f"Remove the {m[1].lower()} {code(m[2])} with everything in it."
    return ""


_PART = {"html": "the template, which describes what is shown", "css": "the styles", "scss": "the styles"}


def _component(language: str, source: bytes, start: int, end: int, level: str, purpose_of: Callable[[str], str] | None) -> dict:
    """A Vue or Svelte file: each part is read as what it is, and the results are put one after the other."""
    total = max(1, source.count(b"\n") + (not source.endswith(b"\n")))
    start, end = sorted((max(1, min(start, total)), max(1, min(end, total))))
    name = BY_ID[language].name
    found = [(inner, explain_selection(inner, text, a, b, level, purpose_of)) for inner, text, a, b in components.parts(language, source, start, end)]
    if len(found) == 1:
        return found[0][1]
    if not found:
        return explain_selection("text", source, start, end, level)
    out = found[0][1] | {"start": start, "end": end}
    for key, value in out.items():
        if isinstance(value, list):
            rows = [row for _, one in found for row in one[key]]
            out[key] = [r for i, r in enumerate(rows) if r not in rows[:i]] if len(rows) < 200 else rows
    said = [f"Lines {one['start']}–{one['end']} are {_PART.get(inner, 'the script, which holds the data and the behaviour')}. {one['simple']}".strip() for inner, one in found]
    whole = start == 1 and end == total
    return out | {"title": f"{name} component" if whole else f"Lines {start}–{end}", "simple": " ".join(said), "purpose": f"One file that holds a whole {name} component: what it shows, how it behaves and how it looks.",
                  "example": next((one["example"] for _, one in found if one["example"]), ""), "complexity": next((one["complexity"] for _, one in found if one["complexity"]), "")}


def explain_selection(language: str | None, source: bytes, start: int, end: int, level: str = "beginner",
                      purpose_of: Callable[[str], str] | None = None) -> dict:
    """Explain a line range. Always returns the full section set; sections may be empty."""
    if language in components.LANGUAGES:
        return _component(language, source, start, end, level, purpose_of)
    if language in explain_more.LANGUAGES:
        return explain_more.explain(language, source, start, end, level)
    ex = Explainer(language or "text", source, level, purpose_of)
    total = max(1, len(ex.lines))
    start, end = sorted((max(1, min(start, total)), max(1, min(end, total))))
    while start < end and not ex.lines[start - 1].strip():
        start += 1
    while end > start and not ex.lines[end - 1].strip():
        end -= 1
    chosen = "\n".join(ex.lines[start - 1:end]) if ex.lines else ""
    tree = ex.tree = parse_tree(language or "", source)
    base = {"start": start, "end": end, "level": ex.level, "title": "", "simple": "", "purpose": "", "lines": [], "concepts": [], "inputs": [], "outputs": [],
            "effects": [], "execution": [], "edge_cases": [], "example": "", "complexity": "", "limits": []}
    if not chosen.strip():
        return base | {"title": "Empty line", "simple": "There is nothing on this line. Blank lines only separate parts of the code to make it easier to read."}
    if tree is None:
        rows = [{"start": i, "end": i, "text": ex._config_line(ex.lines[i - 1]) or f"Text: {code(ex.lines[i - 1], 80)}.", "depth": 0} for i in range(start, min(end, start + 60) + 1) if ex.lines[i - 1].strip()]
        name = BY_ID[language].name if language in BY_ID else "this file type"
        return base | {"title": f"Lines {start}–{end}" if end > start else f"Line {start}", "simple": rows[0]["text"] if len(rows) == 1 else f"{len(rows)} lines of {name}.",
                       "lines": rows, "limits": ["This file could not be parsed, so this is a line-by-line reading only." if language in BY_ID and BY_ID[language].grammar else
                                             f"There is no syntax parser for {name}, so this is a line-by-line reading only."]}
    root = tree.root_node
    if language in markup.LANGUAGES and (rows := (page := markup.Markup(language, source, ex.level)).explain(root, start, end)):
        name = BY_ID[language].name
        return base | {"title": f"Lines {start}–{end}" if end > start else f"Line {start}", "simple": markup.simple(language, rows, f"A piece of {name}"), "purpose": _MARKUP_ROLE.get(language, "Settings that other programs read. Nothing here runs by itself."), "lines": rows, "edge_cases": page.edges,
                       "execution": [r["text"] for r in rows if r["depth"] == min(x["depth"] for x in rows)][:14], "limits": ["The parser found syntax it does not recognise here, so some details may be missing."] if any(
                           c.has_error and first_line(c) <= end and last_line(c) >= start for c in root.children[:500]) else []}
    if (part := _inside_text(ex, root, start, end)) is not None:
        return base | part
    nodes = ex.statements(root, start, end)
    partial = False
    if not nodes:  # the selection is inside one statement: explain the statement that contains it
        n = root.named_descendant_for_point_range((start - 1, len(ex.lines[start - 1]) - len(ex.lines[start - 1].lstrip())), (end - 1, max(0, len(ex.lines[end - 1].rstrip()) - 1)))
        while n is not None and n.parent is not None and n.parent.type not in BODY and n.parent.parent is not None and n.type not in FUNC:
            if first_line(n.parent) < start and last_line(n.parent) - first_line(n.parent) > 12:
                break
            n = n.parent
        nodes = [n] if n is not None and n is not root else []
        partial = bool(nodes) and first_line(nodes[0]) < start
    if not nodes:
        closing = re.fullmatch(r"[\s)\]}>;,]*(end|fi|done|esac)?[\s)\]}>;,]*", chosen)
        return base | {"title": "Closing line" if closing else f"Line {start}", "simple": "This closes the block that was opened above." if closing else f"{code(chosen)} is part of a larger statement.",
                       "lines": [{"start": start, "end": end, "text": "Closes the block that started above." if closing else sentence(code(chosen)), "depth": 0}]}
    ex.window = min(start, first_line(nodes[0])), max(end, last_line(nodes[-1]))
    nodes_no_comment = [n for n in nodes if n.type not in COMMENT] or nodes
    rows = ex.walk_lines(nodes, max(end, last_line(nodes[-1])) if partial else end)
    if partial:
        rows = [r for r in rows if r["end"] >= start and r["start"] <= end] or rows[:1]
    main = ex.unwrap(nodes_no_comment[0])
    if ex.language == "dart":  # the body is a sibling of the signature
        nodes = [m for n in nodes for m in (n, n.next_named_sibling) if m is not None and (m is n or n.type in ("function_signature", "method_signature") and m.type == "function_body")]
    alone = len(nodes_no_comment) == 1 and _is_function(ex, main)
    if alone and (s := ex.symbol_at(nodes_no_comment[0])):
        ex.given = {p for p in s.params if p}
    facts = _facts(ex, nodes, start, end, int(alone))
    base |= _headline(ex, nodes_no_comment, main, rows, facts, start, end)
    if partial:
        base["limits"].append(f"The selection is part of a statement that starts on line {first_line(nodes[0])}.")
    if any(n.has_error for n in nodes):
        base["limits"].append("The parser found syntax it does not recognise here, so some details may be missing.")
    if ex.too_deep:
        base["limits"].append("The code is nested so deeply here that the innermost parts were not read.")
    if ex.too_long:
        base["limits"].append("The selection is very long, so its details were read only in part.")
    base["lines"] = rows
    told = sorted(ex.concepts, key=lambda c: CONCEPTS[c].basic)  # stable: the rarer ideas first, each group in order of appearance
    if ex.level in ("beginner", "learner"):
        _define(rows, told, ex.first, ex.level)
    shown = [c for c in told if CONCEPTS[c].shown(ex.level)]
    base["concepts"] = [{"id": c, "name": CONCEPTS[c].name, "text": CONCEPTS[c].at(ex.level)} for c in shown[: 6 if ex.easy else 8]]
    base["edge_cases"] = facts["edges"]
    base["effects"] = facts["effects"]
    if ex.level in ("advanced", "deep"):
        d = facts["loop_depth"]
        base["complexity"] = ("No loops in the selection, so its own cost is constant apart from the functions it calls." if d == 0 else
                              f"{'One loop' if d == 1 else f'{d} nested loops'}: about O(n{'' if d == 1 else '^' + str(d)}) steps in the size of the data looped over, multiplied by the cost of whatever the body calls.")
    return base


def _story(ex: Explainer, nodes: list[Node], whole: bool = True) -> str:
    """Every step of a short piece in order; a long one in groups."""
    steps = [n for n in nodes if n.type not in COMMENT and not ex.is_doc(n)]
    if not steps:
        return ""
    if len(steps) == 1:
        return sentence(ex.gist(steps[0]))
    if len(steps) <= 6:
        lead = ["First", *["then"] * (len(steps) - 2), "finally"]
        return " ".join(sentence(f"{w}, {ex.gist(s)}") for w, s in zip(lead, steps, strict=True))
    groups: list[tuple[str, list[Node]]] = []
    for n in steps:
        kind = _kind(ex, n)
        if groups and groups[-1][0] == kind and kind != "loop":
            groups[-1][1].append(n)
        else:
            groups.append((kind, [n]))
    said = [f"{_lines(g)}: {_group(ex, kind, g)}" for kind, g in groups]
    shown = said if len(said) <= 7 else [*said[:5], f"{_lines([n for _, g in groups[5:-1] for n in g])}: {sum(len(g) for _, g in groups[5:-1])} more steps", said[-1]]
    return "It has these parts, in order. " + " ".join(sentence(x) for x in shown)


def _lines(nodes: list[Node]) -> str:
    a, b = first_line(nodes[0]), max(last_line(nodes[-1]), first_line(nodes[-1]))
    return f"Line {a}" if a == b else f"Lines {a} to {b}"


def _kind(ex: Explainer, node: Node) -> str:
    n = ex.unwrap(node)
    if ex._func_value(n) is not None or n.type in FUNC:
        return "function"
    for name, group in (("import", IMPORT), ("class", CLASS), ("loop", LOOP), ("condition", COND), ("return", RETURN), ("assign", ASSIGN), ("call", CALL)):
        if n.type in group:
            return name
    return "step"


def _group(ex: Explainer, kind: str, nodes: list[Node]) -> str:
    if len(nodes) == 1:
        return ex.gist(nodes[0])
    names = [s.name for n in nodes if (s := ex.symbol_at(n) or ex.symbol_at(n, functions=False))] if kind in ("function", "class") else []
    if kind == "assign":
        names = [m[1] for n in nodes if (m := re.match(r"^\s*(?:(?:const|let|var|final|val|auto|static|public|private|export)\s+)*([\w$.@]+(?:\s*,\s*[\w$.@]+)*)\s*(?::[^=]*)?:?=", text(ex.unwrap(n) if n.type == "expression_statement" else n)[:300]))]
    if len(names) < len(nodes):  # some have no plain name: an incomplete list would mislead
        names = []
    listed = f": {join([code(x, 40) for x in names[:5]])}" + (f" and {len(names) - 5} more" if len(names) > 5 else "") if names else ""
    return {"import": f"bring in code from {len(nodes)} other places", "function": f"define {len(nodes)} functions{listed}", "class": f"describe {len(nodes)} kinds of things{listed}", "assign": f"prepare {len(nodes)} values{listed}",
            "condition": f"make {len(nodes)} checks, the first being: {ex.gist(nodes[0], 1)}", "call": f"carry out {len(nodes)} actions, starting with this: {ex.gist(nodes[0], 1)}", "return": ex.gist(nodes[-1])}.get(kind, f"{len(nodes)} steps, starting with this: {ex.gist(nodes[0], 1)}")


def _answers(ex: Explainer, exits: list[dict]) -> tuple[dict | None, list[dict]]:
    """The answer a function works towards, and the ways it can end before that."""
    if not exits:
        return None, []
    def rank(e: dict) -> tuple:
        blank = re.fullmatch(r"(?i)((none|null|nil|undefined|false|0|\"\"|'')(\s*,\s*)?)+|nil\s*,.*|.*,\s*(err|fmt\.errorf\(.*|errors\.new\(.*)|err", e["raw"].strip(), re.S) is not None
        return not blank, e["when"] == "", e["line"]
    main = max(exits, key=rank)
    return main, [e for e in exits if e is not main]


def _function_part(ex: Explainer, node: Node, main: Node, rows: list[dict], f: dict) -> dict:
    s = ex.symbol_at(node)
    name = s.name if s else text(fld(main, "name"))
    summary, how = symbol_summary(s, ex.language) if s else ("", "none")
    params = [p for p in (s.params if s else []) if p]
    fv = ex._func_value(main) or main
    body = [b for b in (ex.body_of(fv) or ([m for m in ex._nested(main)] if ex.language == "dart" else [])) if b.type not in COMMENT and not ex.is_doc(b)]
    answer, early = _answers(ex, f["exits"])
    declared = re.search(r"(?:->|\)\s*:)\s*([\w<>\[\].?| ]+)$", s.signature) if s else None
    declared = declared[1].strip() if declared and declared[1].strip() not in ("None", "void", "Unit", "()") else ""
    ends = bool(body) and (ex.unwrap(body[-1]).type in RETURN or ex._is_tail(ex.unwrap(body[-1])))
    only = ex._returned(ex.unwrap(body[0])) if len(body) == 1 and ex.unwrap(body[0]).type in RETURN else ex.unwrap(body[0]) if len(body) == 1 and ex._is_tail(ex.unwrap(body[0])) else None
    fixed = "" if only is None else f"hands back {code(text(only))} unchanged" if text(only) in params else f"always hands back {ex.phrase(only)}" if re.fullmatch(r"(?i)true|false|none|null|nil|undefined|-?[\d.]+|\"[^\"{$]*\"|'[^']*'", text(only)) else ""
    alone = how == "name" and bool(fixed)
    if alone:  # a name is no evidence against the only line there is
        summary, how = "", "none"
        opener = f"This {'method' if s and s.kind == 'method' else 'function'} does one thing only: it {fixed}. Its name may promise more than that."
    elif how == "name":
        opener = f"Going by its name, this {'method' if s and s.kind == 'method' else 'function'} {summary[0].lower()}{summary[1:]}"
    else:
        opener = summary or f"The source does not describe {code(name)}, so this is read from its steps."
    if ex.easy:
        gets = f" You give it {join([code(p, 30) for p in params])}." if params else "" if ex.language in ("bash", "powershell") else " It needs nothing from you."
        story = f" {_story(ex, body)}" if how != "documentation" and body and not alone else ""
        told = bool(story) and len(body) <= 6  # the story then names every way out
        if f["yields"]:
            gives = f" It hands out values one at a time instead of all at once, for example {f['yields'][0]}." if not told else ""
        elif told and answer:
            gives = ""
        elif answer:
            known = ex.origin(answer["raw"])
            gives = f" It hands back {answer['text']}{f', {known}' if known else ''}." if not (story and ends or alone) else ""
            if early and answer["when"] and len(early) == 1 and not early[0]["when"]:
                gives = f" If {answer['when']}, it hands back {answer['text']}. Otherwise it hands back {early[0]['text']}."
            elif early:
                gives += f" It can also end {'earlier' if early[0]['line'] < answer['line'] else 'another way'}: if {early[0]['when']}, it hands back {early[0]['text']} (line {early[0]['line']}{f'; {len(early) - 1} more on other lines' if len(early) > 1 else ''})." if early[0]["when"] else f" There {'is one more place' if len(early) == 1 else f'are {len(early)} more places'} where it can end with a different answer."
        else:
            gives = f" It is declared to hand back {code(declared)}." if declared else " It does its work without handing back a value." if ex.language not in ("ruby", "powershell", "bash", "r", "scala", "rust", "kotlin") and not (s and s.meta.get("declaration")) and body else ""
        simple = f"{opener}{gets}{story}{gives}"
    else:
        told = _contract(ex, s, params, body, f, answer, early, declared)
        simple = told if ex.level in ("advanced", "deep") and not alone else f"{opener} {told}"  # the purpose stands beside it, an engineer reads it there
    steps = [r for r in rows if r["depth"] == 1 and not r["text"].startswith(("A description", "Docstring", "A note", "Comment"))]
    types = s.meta.get("types", {}) if s else {}
    out = {"title": f"{'Method' if s and s.kind == 'method' else 'Function'} {name}", "simple": simple,
           "purpose": summary.rstrip("." if how == "name" else "") + (" (read from its name; there is no documentation in the source)." if how == "name" else "") if summary else "The source does not say why this exists.",
           "inputs": [{"name": p, "text": f"Declared as {code(types[p])}" if p in types else "Passed in by the caller"} for p in params],
           "outputs": ([{"name": "Returns", "text": answer["text"]}] if answer else []) + [{"name": "Returns early", "text": e["text"] + (f", if {e['when']}" if e["when"] else "")} for e in early[:3]]
           + [{"name": "Hands out", "text": y} for y in f["yields"][:2]] + [{"name": "Can raise", "text": r} for r in f["raises"]],
           "execution": [r["text"] for r in steps][:14], "example": CONCEPTS["function"].analogy, "limits": []}
    if _recursive(ex, s, name, f["calls"]):
        ex.use("recursion")
        out["execution"].append(f"{code(name)} calls itself, so it repeats until a branch returns without calling it again.")
    return out


def _kept(ex: Explainer, writes: list[str], s: Symbol | None = None) -> list[str]:
    """Parts of objects that outlive the call: fields of the object itself, and of objects that came from outside."""
    return [w for w in writes if re.match(r"^(self|this|\$this)\W|^@", w) or re.search(r"\.|->", w) and not ex._made_here(w) and not (s is not None and re.split(r"\.|->", w)[-1] == s.name)]  # app.use = function defines it


def _contract(ex: Explainer, s: Symbol | None, params: list[str], body: list[Node], f: dict, answer: dict | None, early: list[dict], declared: str) -> str:
    """What a programmer wants to know first. Each level answers a different question."""
    exits = len(early) + (answer is not None)
    if ex.level == "learner":  # what goes in, what comes out, and which ideas to look for
        return _learner(ex, s, params, f, answer, declared)
    if ex.level == "intermediate":  # how is it used, and how does it do its job
        takes = f"Takes {join([code(p, 40) for p in params])}" if params else "Takes no arguments"
        gives = f"; returns {answer['text']}" if answer else f"; yields {f['yields'][0]}" if f["yields"] else f"; declared to return {code(declared)}" if declared else ""
        how = [ex.gist(b, 1) for b in body[:4]]
        rest = f" and {len(body) - 4} more" if len(body) > 4 else ""
        return f"{takes}{gives}." + (f" In {len(body)} step{'s' if len(body) != 1 else ''}: {'; '.join(how)}{rest}." if how else "")
    turned = answer is not None and answer["when"] and len(early) == 1 and not early[0]["when"]
    either = f"Returns {answer['text']} when {answer['when']}; otherwise {early[0]['text']}." if turned and answer else ""
    called = list(dict.fromkeys(whole for _, n, _, own, whole in f["calls"] if n and own and len(whole) < 60))
    return " ".join(_paths(ex, s, f, answer, early, exits, either, called) if ex.level == "advanced" else _reliance(ex, s, params, f, answer, early, exits, either, called))


def _paths(ex: Explainer, s: Symbol | None, f: dict, answer: dict | None, early: list[dict], exits: int, either: str, called: list[str]) -> list[str]:
    """Advanced: which ways there are through it, what it changes, and which errors leave it."""
    shape = [f"{n} {word}{'' if n == 1 else 's' if word[-2:] != 'ch' else 'es'}" for n, word in ((f["branches"], "branch"), (f["loops"], "loop"), (f["awaits"], "suspension point")) if n]
    out = [f"Control flow: {join(shape) if shape else 'a straight line'}" + (f", {exits} ways out" if exits > 1 else "") + "."]
    if either:
        out.append(either)
    elif early:
        out.append(f"Leaves early {'when ' + early[0]['when'] if early[0]['when'] else 'on line ' + str(early[0]['line'])}, returning {early[0]['text']}.")
    if f["raises"]:
        out.append(f"Raises {join(f['raises'])}.")
    if answer and not early:
        out.append(f"Returns {answer['text']}.")
    if state := _kept(ex, f["writes"], s):
        own = all(re.match(r"^(self|this|\$this|@)", w) for w in state)
        out.append(f"Changes {'the state of its object' if own else 'objects that others hold as well'}: {join([code(w) for w in state[:5]])}.")
    if f["repeated"]:
        out.append(f"Calls {join([code(c, 40) for c in f['repeated'][:3]])} inside a loop, so once per element.")
    if ex.language in THROWS and not f["guarded"] and called:
        out.append(f"An error raised by {join([code(c, 40) for c in called[:4]], 'or')}{' or a later call' if len(called) > 4 else ''} is not caught here.")
    return out


def _reliance(ex: Explainer, s: Symbol | None, params: list[str], f: dict, answer: dict | None, early: list[dict], exits: int, either: str, called: list[str]) -> list[str]:
    """Deep: what it depends on, what it takes for granted and what callers have to be ready for."""
    out = []
    if called:
        out.append(f"Depends, in this order, on {join([code(c, 40) for c in called[:8]])}{f' and {len(called) - 8} more' if len(called) > 8 else ''}.")
    if s is not None and ex.language in LOOSE:  # elsewhere the compiler checks this
        inside = list(range(s.start_line + 1, s.end_line + 1))
        asks = [f"of {code(p, 30)} that {join(needs[:2])}" for p in params if (needs := ex._needs(re.sub(r"^[*&$@]+", "", p), inside))]
        if asks:
            out.append(f"It takes for granted {'; '.join(asks[:3])}.")
    kinds = list(dict.fromkeys(e["text"] for e in [answer, *early] if e))
    if either:
        out.append(either)
    elif exits > 2:
        out.append(f"Callers can get {len(kinds)} different answers: {'; '.join(kinds[:4])}{'; and more' if len(kinds) > 4 else ''}." if len(kinds) > 1 else f"Every way out gives {kinds[0]}.")
    elif early:
        out.append(f"Callers have to tell {early[0]['text']} from {answer['text']}." if answer else "")
    state = _kept(ex, f["writes"], s)
    if state and f["raises"]:
        out.append(f"When it stops with {join(f['raises'][:3], 'or')}, {join([code(w) for w in state[:3]])} may already have been changed.")
    return [x for x in out if x] or [f"It calls nothing and changes nothing outside itself, so only its {'inputs and its answer' if params else 'answer'} can matter to others." if not state else f"Whoever reads {join([code(w) for w in state[:3]])} depends on it."]


_IDEA_WORDS = {"loop": "a loop", "condition": "a condition", "error": "error handling", "comprehension": "a collection built from another", "lambda": "a function without a name", "async": "waiting for a result", "context": "automatic clean-up", "recursion": "recursion", "generator": "values handed out one at a time",
               "switch": "a choice between cases", "ternary": "a choice in one line", "destructuring": "unpacking", "closure": "a function that remembers", "goroutine": "work on the side", "channel": "a channel", "defer": "a step kept for the end", "propagate": "a failure passed on", "state": "state of the screen", "effect": "an effect",
               "endpoint": "a web address", "query": "a database query", "accumulator": "a running total", "slice": "a slice", "fallback": "a fallback value", "regex": "a text pattern"}


def _learner(ex: Explainer, s: Symbol | None, params: list[str], f: dict, answer: dict | None, declared: str) -> str:
    types = s.meta.get("types", {}) if s else {}
    out = [f"In: {join([code(p, 30) + (f' ({code(types[p], 30)})' if p in types else '') for p in params])}." if params else "In: nothing."] if s is not None else []
    if answer:
        known = ex.origin(answer["raw"])
        out.append(f"Out: {answer['text']}{f', {known}' if known else ''}.")
    elif f["yields"]:
        out.append(f"Out: one value after another, such as {f['yields'][0]}.")
    elif s is not None:
        out.append(f"Out: {code(declared)}." if declared else "Out: no value; what counts is what it does.")
    seen = [(ex.first[c], word) for c, word in _IDEA_WORDS.items() if c in ex.first and c in ex.concepts]
    if seen:
        out.append(f"Ideas to look for: {join([f'{word} (line {ln})' for ln, word in sorted(seen)[:4]])}.")
    return " ".join(out)


_VERBS = {"get", "post", "put", "patch", "delete", "all", "head", "options"}
_BARE_SELF = {"java", "csharp", "kotlin", "swift", "cpp", "ruby", "scala", "dart"}  # f() inside a method can mean this.f()


def _recursive(ex: Explainer, s: Symbol | None, name: str, calls: list[tuple[str, str, int, bool, str]]) -> bool:
    """Whether the function calls itself: the same name on another object is another function."""
    method = s is not None and (s.kind in ("method", "constructor") or s.parent is not None and ex.language in _BARE_SELF)
    owner = s.meta.get("owner", "") if s else ""
    for recv, called, argc, *_ in calls:
        if called != name:
            continue
        own = recv in ("self", "this", "$this", "Self", "static", "cls") or bool(recv) and recv == owner
        bare = not recv and (not method or ex.language in _BARE_SELF)
        need = len([p for p in (s.params if s else []) if p])
        if (own or bare) and (ex.language not in _BARE_SELF or argc == need):  # another number of values means another version
            return True
    return False


def _is_function(ex: Explainer, main: Node) -> bool:
    return main.type in FUNC or ex._func_value(main) is not None or main.type in ("function_signature", "method_signature") and ex.language == "dart"


_GLOSSED = {"loop", "error", "return", "condition", "class", "import", "switch", "context", "function", "variable", "call", "parameter"}  # a learner's lines name and explain these themselves


def _define(rows: list[dict], ideas: list[str], first: dict[str, int], level: str) -> None:
    """Explain a term on the line where a reader meets it for the first time. A beginner also needs the most common ones, the rarer ones come first."""
    used: set[int] = set()
    for c in ideas:
        if c not in first or c in ("text", "parameter", "return", "call", "condition", "import") or level == "learner" and (c in _GLOSSED or CONCEPTS[c].basic):
            continue
        at = max((i for i, r in enumerate(rows) if r["start"] <= first[c]), default=None)
        if at is not None and at not in used and len(used) < 6:
            used.add(at)
            rows[at]["text"] += f" ({CONCEPTS[c].name}: {CONCEPTS[c].at(level)})"


def _doc_head(raw: str) -> str:
    """The first sentence of a documentation text, without its quotes and signs."""
    inner = re.sub(r"^\s*(?:[rRbBuUfF]*(?:\"\"\"|\'\'\'|[\"'`])|/\*+|//+!?|#+|<!--)|(?:\"\"\"|\'\'\'|[\"'`]|\*+/|-->)\s*$", "", raw.strip())
    inner = re.sub(r"\n\s*(?:\*|//+|#+)\s?", "\n", inner)
    first = next((x.strip() for x in re.split(r"\n\s*\n", inner) if x.strip()), "")
    return re.sub(r"\s+", " ", re.split(r"(?<=[.!?])\s", first)[0])[:160].replace("`", "'")


def _inside_text(ex: Explainer, root: Node, start: int, end: int) -> dict | None:
    """The selection is a part of a text that runs over several lines: say which text, not what its characters are."""
    lines = ex.lines[start - 1: end]
    col = len(lines[0]) - len(lines[0].lstrip())
    n = root.named_descendant_for_point_range((start - 1, len(lines[0][:col].encode())), (end - 1, max(0, len(lines[-1].rstrip().encode()) - 1)))
    found = None
    for _ in range(8):
        if n is None:
            break
        if n.type in COMMENT or "string" in n.type or n.type in ("template_literal", "heredoc_body", "raw_text"):
            found = n
        elif found is not None or n.type in FUNC | CLASS | BODY:
            break
        n = n.parent
    if found is None or n is None:
        return None
    a, b = first_line(found), last_line(found)
    if a == b or start <= a and end >= b or start == a and found.start_point[1] > col:  # all of it, or the statement that contains it
        return None
    head, owner = _doc_head(text(found)[:3000]), ""
    if found.type in COMMENT:
        after = found.next_named_sibling
        s = ex.symbol_after(after) if after is not None else None
        owner = s.name if s else ""
    elif ex.language == "python":
        box = found.parent if found.parent is not None and found.parent.type == "expression_statement" else found
        body = box.parent
        if body is not None and body.type in ("block", "module") and body.named_children and next((c for c in body.named_children if c.type not in COMMENT), None) == box:
            holder = body.parent if body.type == "block" else None
            owner = text(fld(holder, "name")) if holder is not None else "this file"
    starts = f" It starts on line {a}" + (f" with: “{head}”" if head and not head.endswith("”") else ".")
    if owner:
        whom = owner if owner == "this file" else code(owner)
        simple = f"This belongs to the documentation of {whom}: text for people, which the computer does not carry out.{starts}"
    elif found.type in COMMENT:
        simple = f"This is part of a note for people. The computer ignores it.{starts}"
    else:
        simple = f"This is part of a longer text that the program keeps as a value. Its lines are not steps.{starts}"
    where = f"Line {start}" if start == end else f"Lines {start}–{end}"
    return {"title": f"{where} (documentation)" if owner else f"{where} (text)", "simple": simple, "purpose": f"To tell people what {code(owner) if owner != 'this file' else owner} is for." if owner else "The code around it shows what the text is used for." if found.type not in COMMENT else "To help people who read the code.",
            "lines": [{"start": start, "end": end, "text": "Part of the documentation." if owner else "Part of a note." if found.type in COMMENT else "Part of the text.", "depth": 0}]}


def _headline(ex: Explainer, nodes: list[Node], main: Node, rows: list[dict], f: dict, start: int, end: int) -> dict:
    t = main.type
    out: dict = {"inputs": [], "outputs": [], "execution": [], "example": "", "limits": []}
    is_func = _is_function(ex, main)
    single = len(nodes) == 1
    where = f"line {start}" if start == end else f"lines {start}–{end}"
    returns = [{"name": "Returns", "text": r} for r in f["returns"]] if any(n.type not in CLASS for n in nodes) else []
    raises = [{"name": "Can raise", "text": r} for r in f["raises"]]
    if single and is_func:
        return out | _function_part(ex, nodes[0], main, rows, f)
    if single and t in CLASS | {"type_spec"}:
        s = ex.symbol_at(nodes[0], functions=False)
        name = s.name if s else text(fld(main, "name"))
        members = [x for x in ex.symbols() if x.kind in FUNCTION_KINDS and first_line(nodes[0]) < x.start_line <= last_line(nodes[0]) and (x.parent is None or s is None or ex.symbols()[x.parent].name == s.name)]
        summary = symbol_summary(s, ex.language)[0] if s else ""
        bases = f" It builds on {join([code(b) for b in s.bases])}." if s and s.bases else ""
        if s and s.bases:
            ex.use("inheritance")
        out["title"] = f"{(s.kind if s else 'type').capitalize()} {name}"
        can = f" It has {len(members)} action{'s' if len(members) != 1 else ''}: {join([code(m.name) for m in members[:6]])}{' and more' if len(members) > 6 else ''}." if members else ""
        opener = summary or (f"This describes a kind of thing called {code(name)}." if ex.easy else f"Defines {code(name)}.")
        out["simple"] = opener + bases + can if ex.easy else _type_part(ex, s, opener, members) or opener + bases + can
        out["purpose"] = summary or "Not stated in the source."
        out["execution"] = [f"{code(m.name)}: {symbol_summary(m, ex.language)[0] or 'no description in the source'}" for m in members[:14]]
        out["example"] = CONCEPTS["class"].analogy
        fields = (s.meta.get("fields") or []) if s else []
        out["inputs"] = [{"name": x["name"], "text": f"Stored as {code(x['type'])}"} for x in fields[:16]]
        return out
    acc, how = ex.running(main) if t in LOOP else ("", "")
    out["title"] = {True: "Loop"}.get(t in LOOP) or ("Condition" if t in COND else "Import" if t in IMPORT else where.capitalize()) if single else where.capitalize()
    if single and t in LOOP:
        _, item, coll = ex._loop_parts(main)
        body = [b for b in ex.body_of(main) if b.type not in COMMENT]
        if item is not None and coll is not None:
            i, c = code(ex.item_name(item)), ex.phrase(coll)
            if ex.easy:
                did = f"For each one, it does this: {'; then '.join(ex.gist(b, 1) for b in body[:4])}{f'; and {len(body) - 4} more step' + ('s' if len(body) > 5 else '') if len(body) > 4 else ''}." if body else ""
                out["simple"] = f"The computer goes through {c}, taking them one by one and calling the current one {i}. {did}" + (f" When it has been through all of them, {_RUNNING[how].format(code(acc))}." if acc else "")
            else:
                out["simple"] = f"Iterates {c} as {i}" + (f", {_FOLDS[how].format(code(acc))}." if acc else ".")
                if ex.level == "intermediate":
                    out["simple"] += f" Each pass: {'; '.join(ex.gist(b, 1) for b in body[:4])}{'; and more' if len(body) > 4 else ''}." if body else ""
                else:
                    out["simple"] += " " + _contract(ex, None, [], [], f, None, [], "")
        else:
            out["simple"] = rows[0]["text"] + (f" At the end, {_RUNNING[how].format(code(acc))}." if acc else "")
        out["purpose"] = f"To combine every item into one value, {code(acc)}." if how in _ONE_RESULT else f"To keep a separate amount for each entry of {code(acc)}." if how == "tally" else f"To take something off {code(acc)} for every item." if how == "remainder" else "To do the same work for every item without repeating the code."
        out["execution"] = [rows[0]["text"], *[r["text"] for r in rows[1:8]], "When nothing is left, the program continues below the loop."]
        out["example"] = _worked_example(main, ex, acc) or CONCEPTS["accumulator" if how in _ONE_RESULT else "loop"].analogy
    elif single and t in COND:
        out["simple"] = sentence(ex.gist(main)) + (" Otherwise something else happens; see the steps." if ex.easy and (fld(main, "alternative") is not None or any(c.type in ELSE | ELIF for c in main.named_children)) else "") if ex.easy else rows[0]["text"]
        out["purpose"] = "To choose what happens next, depending on the situation at that moment."
        out["execution"] = [r["text"] for r in rows[:10]]
        out["example"] = CONCEPTS["condition"].analogy
    elif single:
        out["simple"] = rows[0]["text"] if rows else ""
        if ex.easy and "endpoint" in ex.concepts and (steps := ex._nested(main)):
            out["simple"] += f" {_story(ex, steps)}"
        out["purpose"] = {True: "To make code from elsewhere usable here."}.get(t in IMPORT, "One step of the code around it. See Repository context for where it belongs.")
        out["execution"] = [r["text"] for r in rows[:10]]
        lead = next((c for c in ex.concepts if CONCEPTS[c].analogy), None)
        out["example"] = CONCEPTS[lead].analogy if lead else ""
    else:
        steps = [n for n in nodes if not ex.is_doc(n)] or nodes
        tops = [r for r in rows if r["depth"] == 0]
        if ex.easy:
            out["simple"] = f"These {end - start + 1} lines run from top to bottom. {_story(ex, steps)}"
        elif ex.level == "intermediate":
            out["simple"] = f"{len(steps)} consecutive statements: {'; '.join(ex.gist(n, 1) for n in steps[:5])}{f'; and {len(steps) - 5} more' if len(steps) > 5 else ''}."
        else:
            used, made = join([code(r) for r in f["reads"][:6]]), join([code(w) for w in f["writes"][:6]])
            out["simple"] = f"{len(steps)} consecutive statements." + (f" They depend on {used}" if used else "") + (f"{' and' if used else ' They'} set or change {made}" if made else "") + ("." if used or made else "") + " " + _contract(ex, None, [], [], f, None, [], "")
        out["purpose"] = "A group of steps that run one after another."
        out["execution"] = [r["text"] for r in tops[:14]]
        lead = next((c for c in ex.concepts if CONCEPTS[c].analogy), None)
        out["example"] = CONCEPTS[lead].analogy if lead else ""
    out["inputs"] = [{"name": r, "text": "Used here, set earlier"} for r in f["reads"]]
    out["outputs"] = [{"name": w, "text": "Set or changed here"} for w in f["writes"]] + returns + raises
    return out


def _type_part(ex: Explainer, s: Symbol | None, opener: str, members: list[Symbol]) -> str:
    """A type for everyone but beginners. Each level looks at another side of it."""
    if s is None:
        return ""
    fields = list({x["name"]: x for x in [*(s.meta.get("fields") or []), *(s.meta.get("attrs") or [])] if x.get("name")}.values())
    makers = [m for m in members if m.kind == "constructor"]
    others = [m for m in members if m.kind != "constructor"]
    public = [m for m in others if not m.name.startswith(("_", "#"))]
    bases = join([code(b) for b in s.bases[:4]])
    if ex.level == "learner":
        holds = f" Each object of it keeps {join([code(x['name']) for x in fields[:6]])}{' and more' if len(fields) > 6 else ''}." if fields else ""
        made = f" A new one is made from {join([code(p) for p in makers[0].params[:5] if p])}." if makers and any(makers[0].params) else ""
        return f"{opener}{holds}{made}" + (f" What is missing here comes from {bases}." if bases else "") + (f" Its methods: {join([code(m.name) for m in others[:6]])}{' and more' if len(others) > 6 else ''}." if others else "")
    if ex.level == "intermediate":
        offers = [f"{code(m.name)} ({said[0].rstrip('.').lower() if said[1] == 'name' else said[0].rstrip('.')})" if (said := symbol_summary(m, ex.language))[0] else code(m.name) for m in public[:4]]
        return opener + (f" Extends {bases}." if bases else "") + (f" {len(public)} public method{'s' if len(public) != 1 else ''}: {'; '.join(offers)}{'; and more' if len(public) > 4 else ''}." if public else f" {len(fields)} fields and no public methods." if fields else "")
    setters: dict[str, list[str]] = {}
    lines = ex._bare_lines()
    for m in others:
        for i in range(m.start_line, m.end_line + 1):
            for w in re.findall(r"(?:self|this|\$this)(?:\.|->)(\w+)\s*(?:[+\-*/|]|:)?=(?!=)", lines.get(i, "")):
                setters.setdefault(w, []).append(m.name)
    if ex.level == "advanced":
        shared = [f"{code(w)} in {join([code(x) for x in dict.fromkeys(v)][:3])}" for w, v in list(setters.items())[:4]]
        waits = [m.name for m in others if m.meta.get("async")]
        said = [f"State that changes after construction: {'; '.join(shared)}." if shared else "No method changes a field of the object where this can be seen, so it can be shared as it is." if others and fields else "",
                f"Asynchronous: {join([code(x) for x in waits[:5]])}." if waits else "", f"Calls that are not answered here go to {bases}." if bases else ""]
        return " ".join(x for x in said if x)
    empty = [m.name for m in others if re.search(r"NotImplementedError|abstract|NotImplemented\b", " ".join(ex.lines[m.start_line - 1:m.end_line])[:4000])]
    inner = [m.name for m in others if m.name.startswith("_") and not m.name.startswith("__")]
    said = [f"A subclass has to supply {join([code(x) for x in empty[:5]])}." if empty else "", f"{join([code(x) for x in inner[:4]])} {'is' if len(inner) == 1 else 'are'} marked as internal, but nothing stops other code from using {'it' if len(inner) == 1 else 'them'}." if inner else "",
            f"Methods depend on each other through {join([code(w) for w in list(setters)[:4]])}: the order of calls matters." if setters else "", f"A change in {bases} changes this type as well." if bases else ""]
    return " ".join(x for x in said if x)


def _worked_example(loop: Node, ex: Explainer, acc: str) -> str:
    """Trace a simple sum loop with small numbers. Only for ``acc += item`` bodies."""
    _, item, coll = ex._loop_parts(loop)
    body = [ex.unwrap(b) for b in ex.body_of(loop)]
    if not acc or item is None or coll is None or len(body) != 1:
        return ""
    if re.fullmatch(rf"{re.escape(acc)}\s*\+=\s*{re.escape(text(item))};?", text(body[0]).strip()):
        return (f"If {code(text(coll), 30)} were 5, 10 and 3, and {code(acc)} started at 0: after the first round {code(acc)} is 5, "
                f"after the second it is 15, and after the third it is 18. {CONCEPTS['accumulator'].analogy}")
    return ""

"""Syntax-tree extraction: symbols, imports, calls and references for every registered language."""

from __future__ import annotations

import re
import threading

from tree_sitter import Node, Parser, Tree
from tree_sitter_language_pack import get_parser

from . import classes, components, configuring, elixir, frameworks, pages, solidity, styles
from .imports import IMPORTERS
from .languages import BY_ID, Language
from .model import FUNCTION_KINDS, GIVEN, PARENT, CallRef, ImportRef, ParsedFile, Symbol
from .templates import neutralise

MAX_PARSE_BYTES = 1_500_000
# Limits on how much work one file can cause. Finding a node's parent or neighbour is slow deep inside a tree and in a
# long run of unparsable text, so both are cut short. Hand-written code stays far below all three.
_FUNCTIONAL = {"apply", "accept", "run", "call", "invoke", "Invoke", "test", "get"}
_INVOKES = {"java": _FUNCTIONAL, "kotlin": _FUNCTIONAL, "scala": _FUNCTIONAL, "csharp": {"Invoke"}, "python": {"__call__"}, **dict.fromkeys(("javascript", "jsx", "typescript", "tsx"), {"call", "apply"})}  # calls on a value that is itself a function
_TYPED_OVERLOADS = {"java", "csharp", "cpp", "kotlin", "swift", "scala"}
_LITERALS = [("string", re.compile(r"^@?\"")), ("char", re.compile(r"^'")), ("int", re.compile(r"^-?\d[\d_]*$")), ("long", re.compile(r"^-?\d[\d_]*[lL]$")), ("double", re.compile(r"^-?\d*\.\d+[dD]?$")), ("float", re.compile(r"^-?[\d.]+[fF]$")),
             ("bool", re.compile(r"^(true|false)$")), ("null", re.compile(r"^(null|nil|nullptr)$"))]
_ROUTE_VERBS, _QUOTES = {"get", "post", "put", "patch", "delete", "all"}, ('"', "'", "`")
MAX_DEPTH, MAX_ERROR_CHILDREN, MAX_NODES = 250, 1500, 700_000
_COMMENTS = {"comment", "line_comment", "block_comment", "multiline_comment", "doc_comment", "documentation_comment"}
_NAME_TYPES = {"identifier", "type_identifier", "simple_identifier", "name", "constant", "property_identifier",
               "field_identifier", "function_name", "word", "message_name", "service_name", "rpc_name", "enum_name",
               "namespace_identifier", "private_property_identifier"}
_BASE_NODES = {"class_heritage", "superclass", "super_interfaces", "extends_interfaces", "extends_type_clause", "base_clause",
               "class_interface_clause", "base_list", "base_class_clause", "delegation_specifier", "delegation_specifiers",
               "inheritance_specifier", "interfaces", "mixins", "extends_clause"}
_BASE_NOISE = {"extends", "implements", "with", "public", "private", "protected", "virtual", "by", "class"}
_CALLEE = re.compile(r"([A-Za-z_$@][\w$\-]*[!?]?)$")
_ABOUT_ELSE = re.compile(r"@(?:module|file|fileoverview|typedef|callback|namespace|license|copyright|package|defgroup|name|class(?=\s+\w)|event|template\s+\w+\s*$)\b|\bcopyright\b|\blicen[cs]ed?\b|^\W*(?:module|private|public) (?:dependencies|exports|variables|helpers|methods|constants)\b", re.I)
_BEFORE_CODE = _COMMENTS | {"php_tag", "hash_bang_line", "package_declaration", "package_clause", "namespace_definition", "preproc_ifdef", "preproc_def", "import_declaration", "namespace_use_declaration"}
_SHELL_BUILTINS = {"echo", "cd", "exit", "return", "local", "export", "set", "test", "[", "printf", "read", "shift", "true",
                   "false", "eval", "exec", "trap", "unset", "source", ".", ":"}
_JS = {"javascript", "jsx", "typescript", "tsx"}
_ARG_PARENTS = {"arguments", "argument_list", "argument", "value_argument", "jsx_expression", "keyword_argument", "pair", "array"}
_QUALIFIER = re.compile(r"([A-Za-z_]\w*(?:(?:\.|::|\\)\w+)*)(\.|::|\\|->|\?\.)$")  # what stands before a name: "typing." in typing.Mapping
_RUBY_VALUES = {"body_statement", "element_reference", "argument_list", "interpolation", "binary", "unary", "if", "unless", "if_modifier", "unless_modifier", "pair", "array", "return", "then", "else",
                "conditional", "when", "case", "while", "until", "parenthesized_statements", "block_body", "operator_assignment", "splat_argument", "block_argument"}
_FUNC_VALUES = {"arrow_function", "function_expression", "generator_function"}
_NAMES = {"identifier", "simple_identifier", "variable_name", "attribute", "member_expression", "selector_expression", "scoped_identifier", "member_access_expression"}
_TYPE_PARENTS = {"type", "generic_type", "type_annotation", "type_parameter", "union_type", "type_arguments", "type_argument_list", "generic_name", "user_type",
                 "nullable_type", "named_type"}
# Statements that give a name inside a function: node type -> (field holding the name, field holding the value).
_LOCALS = {"assignment": ("left", "right"), "assignment_expression": ("left", "right"), "assignment_statement": ("left", "right"),
           "variable_declarator": ("name", "value"), "init_declarator": ("declarator", "value"), "let_declaration": ("pattern", "value"),
           "short_var_declaration": ("left", "right"), "val_definition": ("pattern", "value"), "var_definition": ("pattern", "value"),
           "initialized_variable_definition": ("name", "value"), "for_statement": ("left", ""), "for_in_statement": ("left", ""),
           "as_pattern": ("alias", ""), "for_expression": ("pattern", ""), "range_clause": ("left", ""), "for_range_loop": ("declarator", ""),
           "enhanced_for_statement": ("name", ""), "foreach_statement": ("left", ""), "named_expression": ("name", "value"), "catch_clause": ("parameter", ""), "catch_formal_parameter": ("name", ""), "catch_declaration": ("name", ""),
           "declaration_pattern": ("name", ""), "type_switch_statement": ("alias", ""), "exception_variable": ("", ""), "case_pattern": ("", ""), "for_in_loop": ("pattern", "")}
_UNNAMED = {"arrow_function", "function_expression", "lambda", "lambda_expression", "func_literal", "closure_expression", "lambda_literal", "anonymous_function",
            "anonymous_method_expression", "for_in_clause", "do_block", "generator_function"}
_ONLY_REBINDS = {"javascript", "jsx", "typescript", "tsx", "java", "csharp", "c", "cpp", "rust", "go", "dart", "kotlin", "scala", "swift"}
_IN_COMPREHENSION = {"argument_list", "keyword_argument", "pair", "list", "tuple", "dictionary", "list_comprehension", "set_comprehension", "generator_expression", "dictionary_comprehension"}
_RUST_BINDS = {"match_expression", "let_condition", "for_expression", "closure_expression", "let_declaration"}
_MAKES = re.compile(r"(?:create|make|build|init|start|setup|get|load|read|run|mount|open|connect|new|parse|compute|calculate|fetch)(?:[A-Z]|$)")  # what comes back is the thing that is named
_MAKES_FUNCTIONS = {"createAsyncThunk", "createSelector", "createHandler", "createAction", "createServerFn", "createReducer", "createMiddleware", "createEffect", "createRouteHandler", "makeHandler", "buildHandler"}
_WORKS_OUT = {"lazy", "dynamic", "loadable", "lazyWithRetry", "defineAsyncComponent", "map", "flatMap", "filter", "reduce", "reduceRight", "find", "findIndex", "findLast", "some", "every", "sort", "toSorted", "forEach", "each", "then", "catch", "finally", "replace", "replaceAll", "from", "setTimeout", "setInterval", "setImmediate",
              "requestAnimationFrame", "queueMicrotask", "nextTick", "describe", "context", "suite", "it", "test", "beforeEach", "afterEach", "beforeAll", "afterAll", "before", "after", "on", "once", "addEventListener", "addListener", "subscribe", "watch", "watchEffect",
              "createServer", "readFile", "exec", "spawn", "keyBy", "groupBy", "sortBy", "mapValues", "times", "range", "transaction", "$transaction", "withTransaction", "all", "race", "require", "import", "expect", "assert", "throws", "use", "listen", "$", "jQuery", "ready", "act", "waitFor", "render", "renderHook"}
_SAME_ITEMS = r"iter|iter_mut|into_iter|drain|filter|skip|take|rev|cloned|copied|skip_while|take_while|inspect|by_ref|peekable|step_by"
_LOOPS = {"for_statement", "for_in_statement", "foreach_statement", "enhanced_for_statement"}
_EACH_METHODS = {"forEach", "each", "find_each", "map", "ForEach", "for_each"}
_STATIC = {"java", "go", "typescript", "tsx", "csharp", "kotlin", "rust", "swift", "scala", "dart", "c", "cpp", "php"}
_OVERLOADS = {"java", "csharp", "cpp", "typescript", "tsx", "kotlin", "swift", "scala"}
_MADE_GO = re.compile(r"^[&*]?(?:\w+\.)*([A-Z]\w*[a-z]\w*)\s*\{")  # in Go, Name(...) is a call and not a new object
_MADE = re.compile(r"^(?:await\s+)?[&*]?(?:new\s+)?(?:\w+\.)*([A-Z]\w*[a-z]\w*)\s*(?:<[^>()]*>)?(?:\.new\b|::new\b|::default\b|[({])")
_MANY = r"\b(?:list|List|Sequence|Iterable|Iterator|set|Set|tuple|Collection|IEnumerable|IList|MutableList|Array|Vec|Seq)"
# How a declaration says "many of these"; the flag marks spellings where the type comes before the name.
_ELEMENT = [(re.compile(rf"\b(\w+)\s*:\s*&?{_MANY}[\[<](?:Box<dyn\s+)?([A-Z]\w+)"), False), (re.compile(r"\b(\w+)\s*:\s*&?\[(?:Box<dyn\s+|&)?([A-Z]\w+)"), False),
            (re.compile(r"\b(\w+)\s*:\s*([A-Z]\w+)\[\]"), False), (re.compile(rf"{_MANY}<([A-Z]\w+)>\s+(\w+)"), True),
            (re.compile(r"\b([A-Z]\w+)\[\]\s+(\w+)"), True), (re.compile(r"\b(\w+)\s+\[\]\*?(?:\w+\.)?([A-Z]\w+)"), False),
            (re.compile(r"\bvector<(?:\w+::)*([A-Z]\w+)\s*\*?>\s*&?\s*(\w+)"), True)]
_EACH = re.compile(r"\bfor\s*\(?\s*(?:(?:const|let|var|val)\s+|_\s*,\s*)*(\w+)\s+(?:in|of|:=\s*range)\s+&?(?:mut\s+)?(\w+)|\bforeach\s*\(\s*var\s+(\w+)\s+in\s+(\w+)"
                   r"|\bfor\s*\(\s*(?:const\s+)?auto\s*[&*]?\s*(\w+)\s*:\s*(\w+)")
_LOCAL_TYPES = {
    "java": re.compile(r"^\s*(?:final\s+)?([A-Z]\w+)(?:<[^>\n]*>)?\s+(\w+)\s*[=;:]", re.M), "csharp": re.compile(r"^\s*([A-Z]\w+)\??(?:<[^>\n]*>)?\s+(\w+)\s*[=;]", re.M),
    "cpp": re.compile(r"^\s*(?:const\s+)?(?:\w+::)*([A-Z]\w+)(?:<[^>\n]*>)?\s*[&*]?\s*(\w+)\s*[=;({]", re.M), "dart": re.compile(r"^\s*(?:final\s+|late\s+)*([A-Z]\w+)\??\s+(\w+)\s*[=;]", re.M),
}
_LOCAL_TYPES_AFTER = re.compile(r"\b(?:const|let|var|val)\s+(?:mut\s+)?(\w+)\s*:?\s*[&*]?(?:mut\s+)?(?:\w+\.)?([A-Z]\w+)\b(?=\s*(?:[=;<|?]|$))", re.M)
_INJECTED = re.compile(r"\b(\w+)\s*(?::\s*\w+\s*)?=\s*inject\(\s*([A-Z]\w+)")
_FIELD = re.compile(r"\b(?:private|protected|public|internal|readonly|final|var|val|let)\s+(?:(?:static|readonly|final|val|var)\s+)*(?:([A-Z]\w+)\??(?:<[^>]*>)?\s+\$?(\w+)\s*[;=,){]|(\w+)\s*[?!]?\s*:\s*([A-Z]\w+))")
_GO_FIELD = re.compile(r"^\s+(\w+)\s+\*?(?:\w+\.)?([A-Z]\w+)", re.M)
_PLAIN_FIELD = re.compile(r"(?:^\s+|[{,]\s*)(?:pub(?:\(\w+\))?\s+)?(\w+)\??\s*:\s*(?:&(?:mut\s+)?|Arc<|Box<|Rc<|dyn\s+)*([A-Z]\w+)", re.M)
_GO_PLAIN = {"string", "int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "float32", "float64", "bool", "byte", "rune", "error", "any", "uintptr", "func", "chan", "interface"}
_SQL = re.compile(r"\b(DELETE\s{1,20})?(FROM|INTO|UPDATE|JOIN)\s+[\"`\[]?([A-Za-z_]\w*)", re.I)
_SQL_HEAD = re.compile(r"\b(?:INSERT\s{1,20}INTO|UPDATE\s{1,20}\S{1,120}\s{1,20}SET|DELETE\s{1,20}FROM)\b", re.I)
_SQL_SELECT, _SQL_FROM = re.compile(r"\bSELECT\b", re.I), re.compile(r"\bFROM\b", re.I)
MAX_SQL = 20_000  # characters of one string literal examined for table names


_LOCAL = threading.local()


def _parser(grammar: str) -> Parser:
    """One parser per thread: a parser refuses to be used by two threads at once."""
    mine = _LOCAL.__dict__.setdefault("parsers", {})
    if grammar not in mine:
        mine[grammar] = get_parser(grammar)
    return mine[grammar]


def parse_bytes(grammar: str, source: bytes) -> Tree:
    """Parse from plain bytes. A read callback would allow a time limit, but every later ``Node.text`` calls it again.

    Some grammars take minutes on a few KB made to provoke them, so callers run this in a process with a deadline.
    """
    return _parser(grammar).parse(source)


def parse_tree(language: str, source: bytes) -> Tree | None:
    language, source = components.unwrap(language, source)
    lang = BY_ID.get(language)
    if not lang or not lang.grammar or len(source) > MAX_PARSE_BYTES:
        return None
    return parse_bytes(lang.grammar, neutralise(language, source))


def looks_like_sql(raw: str) -> bool:
    """Linear in the text: each keyword is searched for on its own, never as one pattern with a gap in it."""
    if _SQL_HEAD.search(raw):
        return True
    first = _SQL_SELECT.search(raw)
    return first is not None and _SQL_FROM.search(raw, first.end()) is not None


def text(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def _without_arguments(s: str, keep: int) -> str:
    """Empty the brackets of nested calls: what a chain gives back does not depend on what is passed deep inside."""
    if s.count("(") <= keep:
        return s
    out, depth = [], 0
    for ch in s:
        if ch == ")":
            depth -= 1
        if depth <= keep:
            out.append(ch)
        if ch == "(":
            depth += 1
    return "".join(out) if depth == 0 else s


def children_of(n: Node) -> list[Node]:
    return n.children[:MAX_ERROR_CHILDREN] if n.type == "ERROR" else n.children


def _squash(s: str, limit: int = 240) -> str:
    s = s[: limit * 8]  # enough to fill the limit unless the text is mostly blank
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _clean_comment(s: str) -> str:
    lines = []
    for ln in s.strip().splitlines():
        ln = re.sub(r"^\s*(?:/\*\*?|\*/|///?!?|//|#+!?|--+|\*|;+)\s?", "", ln)
        ln = re.sub(r"\*/\s*$", "", ln).rstrip()
        lines.append(re.sub(r"</?summary>", "", ln))
    return "\n".join(lines).strip()


class Extractor:
    def __init__(self, lang: Language, source: bytes, window: tuple[int, int] | None = None):
        self.holders: dict[str, int] = {}  # name -> first class, namespace or other non-function with it
        self.window = window  # first and last line to look at; None for the whole file
        self.lang, self.src = lang, source
        self.out = ParsedFile(language=lang.id)
        self.importer = IMPORTERS.get(lang.id)
        self.is_js = lang.id in _JS
        self.templated = False
        self.inner: dict[int | None, set[str]] = {}  # names that only exist inside an unnamed function or comprehension
        self.pending: list[tuple[int, int]] = []  # decorators waiting for the symbol below them
        self.patterns: dict[int, dict[str, str]] = {}  # Rust: function -> name bound by a pattern -> where its type comes from
        self.spread: list[tuple[str, int]] = []  # modules whose names this file passes on
        self.covered: list[tuple[CallRef, str]] = []  # calls on a parameter of an unnamed function
        self.mentioned: dict[int, set[str]] = {}  # function -> names that it hands on
        self.global_names: dict[int, set[str]] = {}
        self.declared: dict[int, dict[str, str]] = {}  # C++: function -> variable -> its type as written
        self.each: dict[int, dict[str, str]] = {}  # function -> loop variable -> what is gone through
        self.locals: dict[int, dict[str, str | None]] = {}  # function -> name -> value text (None when set more than once)

    # -- symbols ---------------------------------------------------------
    def _name(self, n: Node) -> tuple[str, Node | None]:
        lid = self.lang.id
        if lid in ("c", "cpp") and n.type == "function_definition":
            d = n.child_by_field_name("declarator")
            while d is not None and d.type not in _NAME_TYPES | {"qualified_identifier", "destructor_name", "operator_name"}:
                d = d.child_by_field_name("declarator") or next((c for c in d.named_children if "declarator" in c.type), None)
            return text(d), d
        if lid == "rust" and n.type == "impl_item":
            t = n.child_by_field_name("type")
            return re.sub(r"<.*", "", text(t), flags=re.S), t
        if lid == "swift" and n.type == "init_declaration":
            return "init", n
        if lid == "sql":
            ref = next((c for c in n.named_children if c.type == "object_reference"), None)
            return text(ref).strip('"`[]'), ref
        named = n.child_by_field_name("name")
        if named is None or lid == "swift" and "type" in named.type and "function" in n.type:
            named = next((c for c in n.named_children if c.type in _NAME_TYPES), named)
        return text(named).strip("\"'"), named

    def _kind(self, n: Node, parent: int | None) -> str | None:
        t, lang = n.type, self.lang
        kind = lang.functions.get(t)
        if kind:
            if kind == "function" and parent is not None and self.out.symbols[parent].kind not in FUNCTION_KINDS | {"namespace", "module"}:
                kind = "method"
            if lang.id == "ruby" and parent is None:
                kind = "function"
            return kind
        kind = lang.types.get(t)
        if not kind:
            return None
        if lang.id in ("c", "cpp") and t.endswith("_specifier") and n.child_by_field_name("body") is None:
            return None
        if lang.id == "rust" and t == "mod_item" and n.child_by_field_name("body") is None:
            return None
        if lang.id == "go":
            body = n.child_by_field_name("type")
            kind = {"struct_type": "struct", "interface_type": "interface"}.get(body.type if body else "", "type")
        elif lang.id == "kotlin" and t == "class_declaration":
            tokens = {c.type for c in n.children}
            kind = "interface" if "interface" in tokens else "enum" if "enum" in tokens else "class"
        elif lang.id == "swift" and t == "class_declaration":
            kind = text(n.child_by_field_name("declaration_kind")) or "class"
            kind = {"extension": "impl", "actor": "class"}.get(kind, kind)
        return kind

    def _signature(self, n: Node) -> str:
        body = n.child_by_field_name("body")
        if body is None:
            body = next((c for c in n.children if c.type in ("block", "function_body", "class_body", "enum_class_body", "body_statement",
                         "script_block", "column_definitions", "message_body", "fields_definition", "statement_block")), None)
        start = n.start_byte
        for c in n.children:  # skip decorators/annotations that lead the declaration
            if c.type in ("decorator", "attribute_list", "annotation", "marker_annotation"):
                start = c.end_byte
            elif c.type == "modifiers":
                anns = [a for a in c.children if "annotation" in a.type]
                start = anns[-1].end_byte if anns else start
                break
            else:
                break
        end = body.start_byte if body is not None else n.end_byte
        sig = self.src[start:min(end, start + 2000)].decode("utf-8", "replace").strip()
        if body is None:
            sig = sig.split("\n", 1)[0]
        return _squash(re.sub(r" ?(?:=>|=|:|\{)$", "", re.sub(r"\s+", " ", sig)))

    def _doc(self, n: Node) -> str:
        if self.lang.id == "python":
            body = n.child_by_field_name("body") if n.type != "module" else n
            first = next((c for c in body.named_children if c.type != "comment"), None) if body else None
            if first is not None and first.type == "expression_statement" and first.named_children:
                first = first.named_children[0]
            if first is not None and first.type == "string":
                return re.sub(r"^[rRuUbBfF]*[\"']{1,3}|[\"']{1,3}$", "", text(first)).strip()[:1500]
        anchor = n
        while anchor.parent is not None and anchor.parent.type in ("export_statement", "decorated_definition", "lexical_declaration",
                                                                   "variable_declaration", "type_declaration", "method_signature", "expression_statement") or \
                anchor.parent is not None and self.is_js and anchor.type == anchor.parent.type == "assignment_expression":
            anchor = anchor.parent
        parts, prev, row = [], anchor.prev_sibling, anchor.start_point[0]
        while prev is not None and len(parts) < 150 and (prev.type in _COMMENTS or prev.type in ("decorator", "attribute_item", "annotation")):
            if prev.type in _COMMENTS:
                end_row = prev.end_point[0] - (1 if prev.end_point[1] == 0 else 0)
                if row - end_row > (1 if parts or not self._stands_alone(prev) else 2):
                    break
                parts.append(text(prev).rstrip("\r\n"))  # Rust counts the line break as part of the comment
            row = prev.start_point[0]
            prev = prev.prev_sibling
        doc = _clean_comment("\n".join(reversed(parts))) if parts else ""
        return "" if doc.startswith(("!/usr", "eslint", "@ts-")) else doc[:1500]

    def _stands_alone(self, comment: Node) -> bool:
        """Whether a ``/** */`` comment also belongs to what follows after one blank line, as some projects write it."""
        raw = text(comment)
        if not raw.startswith("/**") or raw.startswith("/***") or _ABOUT_ELSE.search(raw):
            return False
        words = " ".join(_clean_comment(raw).split())
        before = comment.prev_sibling
        while before is not None and before.type in _BEFORE_CODE:
            before = before.prev_sibling
        return before is not None and re.search(r"[=\-*#]{4}", raw) is None and (" " in words and not words.isupper())

    def _params(self, n: Node) -> list[str]:
        box = n.child_by_field_name("parameters")
        if box is None:
            d = n.child_by_field_name("declarator")
            while d is not None and box is None:
                box = d.child_by_field_name("parameters")
                d = d.child_by_field_name("declarator")
        if box is None:
            box = next((c for c in n.named_children if c.type in ("function_value_parameters", "formal_parameter_list")), None)
        if box is None and self.lang.id == "swift":
            return [text(c.child_by_field_name("name")) for c in n.named_children if c.type == "parameter"]
        if box is None and self.lang.id == "powershell":
            head = self.src[n.start_byte: n.start_byte + 2000].decode("utf-8", "replace")
            m = re.search(r"param\s*\((.*?)\)\s*\n", head, re.S | re.I)
            return re.findall(r"\$(\w+)", m[1]) if m else []
        if box is None:
            return []
        if box.type in ("identifier", "simple_identifier"):
            return [text(box)]
        out = []
        for c in box.named_children:
            if c.type in _COMMENTS or c.type in ("self_parameter", "comma"):
                continue
            node = c
            named = c.child_by_field_name("name") or c.child_by_field_name("pattern")
            if self.lang.id in ("c", "cpp"):
                named = c.child_by_field_name("declarator")
            raw = text(named or node)
            if named is None:
                raw = re.split(r"[:=]", raw)[0].strip().split(" ")[-1] if not raw.startswith(("{", "[")) else raw
            for one in ([text(x) for x in c.children_by_field_name("name")] if self.lang.id == "go" else [raw]):
                one = _squash(one, 60).lstrip("*&$ ") if not one.startswith("**") else one
                if one and one not in ("self", "cls", "this", "void"):
                    out.append(one)
        return out[:24]

    def _bases(self, n: Node) -> list[str]:
        if self.lang.id == "rust" and n.type == "impl_item":
            t = n.child_by_field_name("trait")
            return [re.sub(r"<.*", "", text(t), flags=re.S)] if t is not None else []
        nodes = [n.child_by_field_name("superclasses")] if self.lang.id == "python" else \
                [c for c in n.children if c.type in _BASE_NODES]
        body = n.child_by_field_name("body")
        if self.lang.id in ("ruby", "php") and body is not None:  # what is mixed in comes before the class that is extended
            return (self._mixed_in(body) + self._stated_bases(nodes))[:12]
        return self._stated_bases(nodes)

    def _mixed_in(self, body: Node) -> list[str]:
        """Ruby modules, the last included first, and PHP traits."""
        out: list[str] = []
        for c in body.named_children:
            if c.type == "use_declaration":
                out += [text(x) for x in c.named_children if x.type in ("name", "qualified_name")]
            elif c.type == "call" and c.child_by_field_name("receiver") is None and text(c.child_by_field_name("method")) in ("include", "prepend", "extend"):
                args = c.child_by_field_name("arguments")
                out[:0] = [text(x) for x in args.named_children if x.type in ("constant", "scope_resolution")] if args is not None else []
        return list(dict.fromkeys(out))

    def _stated_bases(self, nodes: list) -> list[str]:
        out: list[str] = []
        for b in filter(None, nodes):
            raw = re.sub(r"\s+", " ", text(b)[:1500])
            if self.lang.id in ("python", "scala", "go"):
                raw = re.sub(r"\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]", "", raw)
            while re.search(r"<[^<>]*>|\([^()]*\)(?=.)", raw) and not raw.startswith("("):
                raw = re.sub(r"<[^<>]*>|\([^()]*\)", "", raw)
            for part in re.split(r"[,\s]+|(?<!:):(?!:)", raw.strip("()<: ")):
                part = part.strip("() {")
                if part and part not in _BASE_NOISE and "=" not in part and re.match(r"^[A-Za-z_\\][\w.:\\]*$", part) and part not in out:
                    out.append(part)
        return out[:12]

    def _exported(self, n: Node, name: str, sig: str) -> bool:
        lid = self.lang.id
        if self.is_js:
            p = n
            while p is not None and p.type not in ("program", "statement_block", "class_body"):
                if p.type == "export_statement":
                    return True
                p = p.parent
            return False
        if lid == "go":
            return name[:1].isupper()
        if lid == "rust":
            return sig.startswith("pub")
        if lid in ("java", "csharp"):
            return "public" in sig.split("(")[0]
        if lid in ("kotlin", "swift", "scala", "php"):
            return not re.search(r"\b(private|fileprivate|protected)\b", sig.split("(")[0])
        if lid == "c":
            return not sig.startswith("static")
        return not name.startswith("_")

    def _decorators(self, n: Node) -> list[str]:
        out = []
        if n.parent is not None and n.parent.type in ("decorated_definition", "export_statement"):
            out += [text(c) for c in n.parent.children if c.type == "decorator"]
        prev = n.prev_sibling
        while self.is_js and prev is not None and prev.type == "decorator":
            out.insert(0, text(prev))
            prev = prev.prev_sibling
        for c in n.children:
            if c.type in ("decorator", "attribute_list"):
                out.append(text(c))
            elif c.type == "modifiers":
                out += [text(a) for a in c.children if "annotation" in a.type]
        return [_squash(d, 200) for d in out]

    def add(self, n: Node, name: str, kind: str, parent: int | None, name_node: Node | None = None, sig: str | None = None,
            func: Node | None = None) -> int:
        sig = self._signature(n) if sig is None else sig
        s = Symbol(name=name[:200], kind=kind, start_line=n.start_point[0] + 1, end_line=n.end_point[0] + (0 if n.end_point[1] == 0 and n.end_point[0] > n.start_point[0] else 1),
                   signature=sig, doc=self._doc(n), parent=parent, exported=self._exported(n, name, sig),
                   bases=self._bases(n) if kind not in FUNCTION_KINDS else [],
                   params=self._params(func or n) if kind in FUNCTION_KINDS else [],
                   name_line=(name_node or n).start_point[0] + 1)
        if decorators := self._decorators(n):
            s.meta["decorators"] = decorators
            if n.parent is not None and n.parent.type == "decorated_definition":
                s.start_line = n.parent.start_point[0] + 1
        if self.is_js and any(c.type == "async" for c in (func or n).children) or sig.startswith("async "):
            s.meta["async"] = True
        if n.type in ("function_signature", "method_signature", "abstract_method_signature") and self.lang.id in ("typescript", "tsx"):
            s.meta["declaration"] = True
        if self.lang.id == "python" and (box := n.parent if n.parent is None or n.parent.type != "decorated_definition" else n.parent.parent) is not None and box.parent is not None and box.parent.type in (
                "if_statement", "elif_clause", "else_clause", "try_statement", "except_clause"):
            s.meta["conditional"] = True
        if kind in FUNCTION_KINDS and parent is not None and self.out.symbols[parent].kind in ("interface", "trait", "protocol") and (
                (func or n).child_by_field_name("body") is not None or any(c.type == "function_body" for c in n.named_children)):
            s.meta["default"] = True  # a promise that comes with its own steps
        if kind in FUNCTION_KINDS and self.lang.id in _OVERLOADS:
            s.meta["arity"] = self._arity(func or n)
        if self.is_js and n.parent is not None and n.parent.type == "export_statement" and any(c.type == "default" for c in n.parent.children):
            self.out.default_export = s.name
        self.out.symbols.append(s)
        if kind not in FUNCTION_KINDS:
            self.holders.setdefault(s.name, len(self.out.symbols) - 1)
        return len(self.out.symbols) - 1

    def _arity(self, n: Node) -> list[int]:
        """[fewest, most] arguments this function accepts; most is -1 when there is no limit."""
        box = n.child_by_field_name("parameters")
        d = n.child_by_field_name("declarator")
        while box is None and d is not None:
            box, d = d.child_by_field_name("parameters"), d.child_by_field_name("declarator")
        if box is None:
            box = next((c for c in n.named_children if c.type in ("function_value_parameters", "formal_parameter_list")), None)
        raw = text(box)[:3000].strip()
        if box is None and (m := re.search(r"\(.*", self._signature(n))):  # Swift keeps parameters next to the name
            depth = 0
            for i, ch in enumerate(m[0]):
                depth += (ch == "(") - (ch == ")")
                if depth == 0:
                    raw = m[0][: i + 1]
                    break
        if raw.startswith("("):
            raw = raw[1:-1]
        depth, start, parts = 0, 0, []
        for i, ch in enumerate(raw):
            if ch in "([{<":
                depth += 1
            elif ch in ")]}" or ch == ">" and raw[i - 1:i] not in ("=", "-"):
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append(raw[start:i])
                start = i + 1
        parts = [x.strip() for x in [*parts, raw[start:]]]
        parts = [x for x in parts if x and x != "void" and not re.match(r"this\s*:", x)]
        rest = [x for x in parts if "..." in x or re.match(r"(?:params|vararg)\b", x) or x.endswith("*") and self.lang.id == "scala"]
        optional = [x for x in parts if x in rest or re.search(r"(?<![=<>!])=(?![=>])", x) or re.match(r"[\w$]+\?\s*:", x)]
        return [len(parts) - len(optional), -1 if rest else len(parts)]

    def _js_member(self, n: Node, func: Node, parent: int | None, also: list[str]) -> int | None:
        """``exports.x = function``, ``app.use = () =>``, ``Foo.prototype.bar = function``."""
        left = n.child_by_field_name("left")
        if left is None or left.type != "member_expression" or left.end_byte - left.start_byte > 200:
            return None
        obj, prop = text(left.child_by_field_name("object")), left.child_by_field_name("property")
        body = func.child_by_field_name("body")
        sig = _squash(self.src[n.start_byte: min(body.start_byte if body else n.end_byte, n.start_byte + 2000)].decode("utf-8", "replace"))
        if obj == "module" and text(prop) == "exports":
            name = text(func.child_by_field_name("name")) or "default"
            idx = self.add(n, name, "function", None, prop, sig=sig, func=func)
            self.out.exports["default"] = name
        elif obj in ("exports", "module.exports"):
            idx = self.add(n, text(prop), "function", None, prop, sig=sig, func=func)
        else:
            owner = obj.removesuffix(".prototype")
            if not re.match(r"^[\w$]+$", owner) or owner == "this":
                return None
            own = text(func.child_by_field_name("name"))
            names = [text(prop), *also]
            idx = self.add(n, own if own in names else names[0], "method", parent, prop, sig=sig, func=func)
            self.out.symbols[idx].meta["owner"] = owner
            if also:
                self.out.symbols[idx].meta["also"] = names
            return idx
        self.out.symbols[idx].exported = True
        return idx

    @staticmethod
    def _object_name(obj: Node) -> str:
        """The variable an object literal is stored in, when it is stored directly."""
        p = obj.parent
        while p is not None and p.type in ("as_expression", "satisfies_expression", "parenthesized_expression"):
            p = p.parent
        if p is not None and p.type == "variable_declarator":
            return text(p.child_by_field_name("name"))
        if p is not None and (p.type == "export_statement" or p.type == "assignment_expression" and text(p.child_by_field_name("left")) == "module.exports"):
            return "default"
        return ""

    @staticmethod
    def _store_name(obj: Node) -> str:
        """The variable behind ``createSlice({ reducers: { add(state) {…} } })`` and other objects that are given in parts."""
        p = obj.parent
        if p is None or p.type != "pair" or text(p.child_by_field_name("key")) not in ("reducers", "extraReducers", "actions", "mutations", "getters", "methods", "computed", "resolvers", "Query", "Mutation"):
            return ""
        for _ in range(6):
            p = p.parent
            if p is None or p.type in ("statement_block", "program"):
                return ""
            if p.type == "variable_declarator":
                return text(p.child_by_field_name("name"))[:60]
            if p.type == "export_statement":
                return "default"
        return ""

    def symbol(self, n: Node, parent: int | None) -> int | None:
        t = n.type
        if self.is_js:
            if t == "variable_declarator":
                return self._js_variable(n, parent)
            if t == "assignment_expression" and n.parent.type != "assignment_expression":
                also, v = [], n.child_by_field_name("right")
                while v is not None and v.type == "assignment_expression":  # res.contentType = res.type = function
                    also.append(text(v.child_by_field_name("left"))[-80:].rsplit(".", 1)[-1])
                    v = v.child_by_field_name("right")
                if v is not None and v.type == "call_expression":
                    v = self._wrapped(v)
                if v is not None and v.type in _FUNC_VALUES:
                    return self._js_member(n, v, parent, also)
            if t == "export_statement" and (v := n.child_by_field_name("value")) is not None and v.type == "call_expression" and (func := self._wrapped(v)) is not None:  # export default wrap(async function show() {...})
                own = func.child_by_field_name("name")
                idx = self.add(n, text(own) or "default", "function", parent, own, sig=_squash(text(n).split("{")[0]), func=func)
                self.out.default_export = self.out.symbols[idx].name
                return idx
            if t in ("arrow_function", "function_expression") and n.parent.type == "arguments":
                return self._route_handler(n, parent) if (idx := self._callback(n, parent)) is None else idx
            if t in ("pair", "method_definition") and n.parent.type == "object":
                v = n.child_by_field_name("value") if t == "pair" else n
                if v is not None and v.type == "call_expression":
                    v = self._wrapped(v)
                if v is None or t == "pair" and v.type not in _FUNC_VALUES:
                    return None
                name, owner = n.child_by_field_name("key" if t == "pair" else "name"), self._object_name(n.parent) or self._store_name(n.parent)
                if not owner or name is None:
                    return None
                idx = self.add(n, text(name).strip("\"'"), "method", parent, name, func=v)
                self.out.symbols[idx].meta["owner"] = owner
                self.out.symbols[idx].exported = owner == "default"
                return idx
            if t == "public_field_definition" or t == "field_definition":
                v = n.child_by_field_name("value")
                nm = n.child_by_field_name("name") or n.child_by_field_name("property")
                if v is not None and v.type == "call_expression":
                    v = self._wrapped(v)
                if v is not None and v.type in ("arrow_function", "function_expression"):
                    return self.add(n, text(nm), "method", parent, nm, func=v)
                return None
        if t == "func_literal" and self.lang.id == "go" and n.parent.type == "argument_list":
            return self._go_handler(n, parent)
        if t == "field_declaration" and self.lang.id == "cpp" and text(n.child_by_field_name("default_value")) == "0":
            d = n.child_by_field_name("declarator")  # pure virtual: a promise that derived classes keep
            while d is not None and d.type != "function_declarator":
                d = next((c for c in d.named_children if "declarator" in c.type), None)
            if d is not None:
                nm = d.child_by_field_name("declarator")
                idx = self.add(n, text(nm), "method", parent, nm, sig=_squash(text(n)))
                self.out.symbols[idx].meta["abstract"] = True
                return idx
        if self.lang.id == "r" and t == "binary_operator":
            rhs = n.child_by_field_name("rhs")
            if rhs is not None and rhs.type == "function_definition":
                lhs = n.child_by_field_name("lhs")
                return self.add(n, text(lhs), "function", parent, lhs, sig=_squash(f"{text(lhs)} <- function{text(rhs.child_by_field_name('parameters'))}"), func=rhs)
        if self.lang.id == "python" and t == "assignment" and parent is None and "module" in (n.parent.type, n.parent.parent.type if n.parent.parent is not None else ""):
            left = n.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                self.add(n, text(left), "variable", None, left, sig=_squash(text(n), 160))
            return None
        if self.lang.id in ("c", "cpp") and t in ("declaration", "field_declaration") and (parent is None or self.out.symbols[parent].kind not in FUNCTION_KINDS):
            return self._prototype(n, parent)
        kind = self._kind(n, parent)
        if not kind:
            return None
        name, node = self._name(n)
        if not name:
            return None
        if self.lang.id in ("cpp", "lua", "ruby") and kind in FUNCTION_KINDS and (m := re.match(r"(.+?)(?:::|\.|:)(~?\w+)$", name, re.S)):
            owner = self.holders.get(m[1])
            idx = self.add(n, m[2], "method", owner if owner is not None else parent, node)
            self.out.symbols[idx].meta["owner"] = m[1]
            return idx
        if self.lang.id == "go" and n.type == "method_declaration":
            recv = re.search(r"\*?([A-Za-z_]\w*)(?:\[.*\])?\s*\)$", text(n.child_by_field_name("receiver")))
            idx = self.add(n, name, "method", None, node)
            if recv:
                self.out.symbols[idx].meta["owner"] = recv[1]
            return idx
        if name in ("__init__", "constructor", "initialize", "__construct"):
            kind = "constructor"
        elif parent is not None and kind == "method" and name == self.out.symbols[parent].name:
            kind = "constructor"
        return self.add(n, name, kind, parent, node)

    def _prototype(self, n: Node, parent: int | None) -> int | None:
        """``int feed(int);`` in a header: a promise that a body elsewhere keeps."""
        d = n.child_by_field_name("declarator")
        while d is not None and d.type in ("pointer_declarator", "reference_declarator"):
            d = d.child_by_field_name("declarator") or next((c for c in d.named_children if "declarator" in c.type), None)
        name = d.child_by_field_name("declarator") if d is not None and d.type == "function_declarator" else None
        if name is None or name.type not in ("identifier", "field_identifier", "destructor_name", "operator_name"):
            return None
        holder = self.out.symbols[parent] if parent is not None else None
        inside = holder is not None and holder.kind not in ("namespace", "module")
        idx = self.add(n, text(name), "constructor" if inside and text(name) == holder.name else "method" if inside else "function", parent, name, sig=_squash(text(n).rstrip(";")), func=d)
        self.out.symbols[idx].meta["declaration"] = True
        return idx

    def _go_handler(self, n: Node, parent: int | None) -> int | None:
        """``r.GET("/x", func(c *gin.Context) {…})``: known by its route, as in JavaScript."""
        callee, first = n.parent.parent.child_by_field_name("function"), n.parent.named_children[0]
        if callee is None or callee.type != "selector_expression" or n.parent.named_children[-1] != n or first.type != "interpreted_string_literal" or first == n:
            return None
        verb, path = text(callee.child_by_field_name("field")), text(first)[1:-1]
        if verb.lower() not in _ROUTE_VERBS | {"handlefunc", "any", "head", "options"} or path and "/" not in path[:9]:
            return None
        name = f"{path} handler" if verb == "HandleFunc" else f"{verb.upper()} {path} handler"
        idx = self.add(n, name, "function", parent, sig=_squash(f"{text(callee)[-60:]}({text(first)}, …)"), func=n)
        self.out.symbols[idx].meta["route"] = True
        self.out.symbols[idx].exported = False
        return idx

    def _callback(self, n: Node, parent: int | None) -> int | None:
        """``it("adds", () => …)`` and ``button.on("click", () => …)``: known by the text beside it."""
        call = n.parent.parent
        callee = (call.child_by_field_name("function") or call.child_by_field_name("constructor")) if call is not None else None
        first = n.parent.named_children[0]
        if callee is not None and callee.type == "member_expression" and text(callee.child_by_field_name("property")) == "use" and frameworks._ROUTER.search(text(callee.child_by_field_name("object"))[-60:]):
            own = n.child_by_field_name("name")
            idx = self.add(n, text(own) or "middleware", "function", parent, own, sig=_squash(f"{text(callee)}(…)"), func=n)
            self.out.symbols[idx].meta["callback"] = "middleware"
            self.out.symbols[idx].exported = False
            return idx
        if callee is None or callee.end_byte - callee.start_byte > 300 or first.type not in ("string", "template_string") or first == n:
            return None
        name, title = text(callee), text(first)[1:-1][:80].strip()
        if not title or "\n" in title:
            return None
        if re.match(r"^(?:it|test|specify|bench)(?:\.\w+)*(?:\(|$)", name):
            called, what = title, "test"
        elif re.search(r"\.(on|once|addEventListener|addListener|subscribe|process)$", name):
            called, what = f"on {title}", "event"
        elif call.type == "new_expression" and name == "Worker":
            called, what = f"on {title}", "event"
        else:
            return None
        own = n.child_by_field_name("name")
        idx = self.add(n, text(own) or called, "function", parent, own, sig=_squash(f"{name}({text(first)}, …)"), func=n)
        self.out.symbols[idx].meta["callback"] = what
        self.out.symbols[idx].exported = False
        return idx

    def _route_handler(self, n: Node, parent: int | None) -> int | None:
        """``app.get("/x", (req, res) => …)``: the function has no name, so it is known by its route."""
        call = n.parent.parent
        callee = call.child_by_field_name("function") if call is not None else None
        if callee is None or callee.type != "member_expression" or n.parent.named_children[-1] != n:
            return None
        verb, box = text(callee.child_by_field_name("property")), callee.child_by_field_name("object")
        if verb not in _ROUTE_VERBS or box.end_byte - box.start_byte > 400:
            return None
        first = text(n.parent.named_children[0])[:300]
        path = re.match(r"^[\"'`](/[^\"'`]*)[\"'`]$", first) or re.search(r"\.route\(\s*[\"'`](/[^\"'`]*)[\"'`]\s*\)", text(box))
        if not path or not frameworks._ROUTER.search(re.split(r"\.route\(", text(box))[0]):
            return None
        own = n.child_by_field_name("name")  # function getOrder(req, res) {...}, written in place
        idx = self.add(n, text(own) or f"{verb.upper()} {path[1]} handler", "function", parent, own, sig=_squash(f"{text(callee)}({first if first[:1] in _QUOTES else ''}, …)"), func=n)
        self.out.symbols[idx].meta["route"] = True
        self.out.symbols[idx].exported = False
        return idx

    def _bound_by_comprehension(self, n: Node, name: str) -> bool:
        """``[item() for item in items]``: the name belongs to the comprehension, whatever it means outside."""
        for _ in range(8):
            n = n.parent
            if n is None or n.type in ("block", "module"):
                return False
            if n.type.endswith(("comprehension", "generator_expression")) and any(
                    c.type == "for_in_clause" and re.search(rf"\b{re.escape(name)}\b", text(c.child_by_field_name("left"))[:300]) for c in n.named_children[:12]):
                return True
        return False

    @staticmethod
    def _wrapped(call: Node, level: int = 0) -> Node | None:
        """The function in ``memo(() => …)`` or ``wrap(log, async (q, r) => …)``: what comes back is that function with something added.

        Not when the call uses the function to work something out: ``xs.map(x => …)``, ``setTimeout(() => …)``.
        """
        callee, args = call.child_by_field_name("function"), call.child_by_field_name("arguments")
        if callee is None or args is None or callee.type not in ("identifier", "member_expression", "call_expression") or level > 3:
            return None
        name = text(callee.child_by_field_name("property") if callee.type == "member_expression" else callee)[:80]
        if name in _WORKS_OUT or _MAKES.match(name) and name not in _MAKES_FUNCTIONS or name.startswith("use") and name[3:4].isupper() and name not in ("useCallback", "useEvent", "useEffectEvent") or callee.type == "member_expression" and name in _ROUTE_VERBS:
            return None
        for a in reversed(args.named_children[:8]):
            if a.type in ("arrow_function", "function_expression"):
                return a
            if a.type == "call_expression" and (inner := Extractor._wrapped(a, level + 1)) is not None:
                return inner
        return None

    def _js_variable(self, n: Node, parent: int | None) -> int | None:
        v, nm = n.child_by_field_name("value"), n.child_by_field_name("name")
        if nm is None or nm.type != "identifier" or v is None:
            return None
        func = self._wrapped(v) if v.type == "call_expression" else v
        if func is not None and func.type in ("arrow_function", "function_expression"):
            body = func.child_by_field_name("body")
            sig = self.src[n.start_byte: body.start_byte if body else n.end_byte].decode("utf-8", "replace")
            return self.add(n, text(nm), "function", parent, nm, sig=_squash(re.sub(r"\s*=>\s*$", "", sig.strip())), func=func)
        if parent is None:
            self.add(n, text(nm), "variable", None, nm, sig=_squash(text(n), 160))
        return None

    # -- calls -----------------------------------------------------------
    def call(self, n: Node, caller: int | None) -> CallRef | None:
        lid, t = self.lang.id, n.type
        kind, recv_node, callee = "call", None, None
        if lid == "dart":
            if not any(c.type == "argument_part" for c in n.children):
                return None
            prev = n.prev_named_sibling
            if prev is None:
                return None
            raw = text(prev).lstrip(".?")
            before = prev.prev_named_sibling
            recv = text(before) if prev.type == "selector" and before is not None else ""
            m = _CALLEE.search(raw)
            return CallRef(m[1], n.start_point[0] + 1, recv[:80], caller) if m else None
        if t.startswith("jsx_"):
            name = text(n.child_by_field_name("name"))
            if not name[:1].isupper():
                return None
            return CallRef(name.rsplit(".", 1)[-1], n.start_point[0] + 1, name.rpartition(".")[0], caller, "render")
        if t in ("new_expression", "object_creation_expression", "instance_expression"):
            kind = "new"
            callee = n.child_by_field_name("constructor") or n.child_by_field_name("type") or \
                next((c for c in n.named_children if c.type not in ("arguments", "argument_list")), None)
        else:
            callee = n.child_by_field_name("function") or n.child_by_field_name("method") or n.child_by_field_name("name") \
                or n.child_by_field_name("macro") or n.child_by_field_name("command_name")
            recv_node = n.child_by_field_name("object") or n.child_by_field_name("receiver") or n.child_by_field_name("scope")
            if callee is None and n.named_children:
                callee = n.named_children[0]
        raw = text(callee)
        if callee is not None and lid not in ("rust", "scala", "kotlin", "swift") and (
                callee.type in ("subscript", "subscript_expression", "index_expression", "element_access_expression", "call", "call_expression") and raw[-1:] in ("]", ")")
                or callee.type == "variable_name"):  # the function is itself the result of an expression
            given = self._arguments(n.child_by_field_name("arguments"))
            return CallRef(re.match(r"[\w$@]*", raw)[0][:80] or "call", n.start_point[0] + 1, _squash(raw, 160), caller, "indirect", argc=given["argc"], args=given["args"])
        if len(raw) > 300:
            raw = raw[-300:]
        raw = re.sub(r"<[^<>]*(?:<[^<>]*>[^<>]*)*>$", "", raw) if kind == "new" or lid in ("typescript", "tsx", "java", "csharp", "rust", "cpp") else raw
        m = _CALLEE.search(raw.rstrip())
        if not m:
            return None
        name = m[1]
        if lid in ("bash",) and (name in _SHELL_BUILTINS or name != raw):
            return None
        head = raw[: m.start(1)].rstrip()
        joint = re.search(r"(?:\?\.|->|::|\.|\\|:)$", head)
        via = joint[0] if joint else "::" if n.child_by_field_name("scope") is not None else "." if recv_node is not None else ""
        recv = text(recv_node)[:400] if recv_node is not None else head[: joint.start()] if joint else head
        ref = CallRef(name, (callee.end_point[0] if callee else n.start_point[0]) + 1, _squash(recv, 80), caller, kind, via=via)
        if lid == "python" and name.isidentifier() and self._bound_by_comprehension(n, re.split(r"\W", recv, maxsplit=1)[0] or name):
            ref.receiver = f"…{ref.receiver}"
        args = n.child_by_field_name("arguments")
        if args is None:
            args = next((c for c in n.named_children if c.type in ("argument_list", "arguments", "call_suffix", "value_arguments")), None)
        if args is not None:
            first = next((c for c in args.named_children if c.type not in _COMMENTS), None)
            raw0 = text(first)[:300] if first is not None else ""
            sm = re.match(r"^\s*[fFrRbu]*([\"'`])(.*?)\1", raw0, re.S)
            ref.arg0 = sm[2] if sm else ""
            given = self._arguments(args)
            ref.argc, ref.args = given["argc"], given["args"]
            if lid == "python" and ref.args and args.parent is not None:
                ref.args = [a if not a or not self._bound_by_comprehension(n, re.split(r"\W", a, maxsplit=1)[0]) else "" for a in ref.args]
            frameworks.on_call(self.out, ref, args, text, self.lang.id)
        return ref

    def _arguments(self, box: Node | None) -> dict:
        """How many arguments a call passes, and which of them are plain names."""
        if box is None:
            return {"argc": 0, "args": ()}
        if box.type == "call_suffix":
            given = self._arguments(next((c for c in box.named_children if c.type == "value_arguments"), None))
            extra = sum(c.type in ("annotated_lambda", "lambda_literal") for c in box.named_children)
            return {"argc": given["argc"] + extra if given["argc"] >= 0 else -1, "args": given["args"]}
        items = [c for c in box.named_children if c.type not in _COMMENTS]
        names = []
        for c in items[:8]:
            while c.type in ("argument", "value_argument") and c.named_child_count:
                c = c.named_children[-1]
            names.append(text(c).lstrip("$") if c.type in _NAMES and c.end_byte - c.start_byte < 80 else self._argument_kind(c) if self.lang.id in _TYPED_OVERLOADS else "")
        spread = any(c.type in ("spread_element", "list_splat", "dictionary_splat", "splat_argument", "variadic_unpacking", "variadic_argument") for c in items)
        return {"argc": -1 if spread else len(items), "args": names if any(names) else ()}

    @staticmethod
    def _argument_kind(n: Node) -> str:
        """What a literal, a new object or a plain call says about its type, marked with # so that it is never taken for a name."""
        raw = text(n)[:200] if n.end_byte - n.start_byte < 200 else ""
        if n.type in ("binary_expression", "unary_expression") and any(c.type in ("==", "!=", "<", ">", "<=", ">=", "&&", "||", "!") for c in n.children):
            return "#bool"
        for kind, rx in _LITERALS:
            if rx.match(raw):
                return f"#{kind}"
        if n.type == "cast_expression" and (m := re.match(r"^\(\s*([\w.]+)", raw)):
            return f"#new {m[1]}"
        if re.fullmatch(r"this\.\w+", raw):
            return raw
        if m := re.match(r"^new\s+([\w.]+)", raw):
            return f"#new {m[1]}"
        return f"#call {raw[:-2]}" if re.fullmatch(r"[\w.]+\(\)", raw) else ""

    def _local(self, n: Node, fields: tuple[str, str], owner: int) -> None:
        """Remember what a name inside a function was set to; it hides anything else with that name."""
        left = n.child_by_field_name(fields[0]) if fields[0] else n
        if n.type == "for_statement" and self.lang.id in ("kotlin", "swift"):
            left = n.child_by_field_name("item") or next((c for c in n.named_children if c.type in ("variable_declaration", "pattern", "simple_identifier")), None)
        if left is None or left.end_byte - left.start_byte > 80:
            return
        known, raw, kind = self.locals.setdefault(owner, {}), text(left), left.type
        rebinds = n.type in ("assignment_expression", "assignment_statement") and self.lang.id in _ONLY_REBINDS
        if n.type == "case_pattern":  # case total: takes any value and calls it total
            names = [raw] if re.fullmatch(r"[a-z_]\w*", raw) else re.findall(r"(?:\bas\s+|[(,\[*]\s*|=\s*)([a-z_]\w*)\s*(?=[,)\]]|$)", raw)
        elif n.type in ("exception_variable", "type_switch_statement", "catch_clause", "named_expression", "for_in_loop") or n.type == "for_statement" and self.lang.id in ("kotlin", "swift"):
            names = re.findall(r"\w+", raw.split(":")[0])
        elif kind in ("identifier", "variable_name", "expression_list", "pattern_list", "tuple_pattern", "simple_identifier", "as_pattern_target"):
            names = re.findall(r"\w+", raw)
        elif kind in _NAMES or kind == "field_expression":
            m = re.match(r"^(?:self|this|\$this)(?:\.|->)(\w+)$", raw)
            names, rebinds = ["." + m[1]] if m else [], False
        elif kind in ("object_pattern", "array_pattern", "pointer_declarator", "reference_declarator"):
            names = re.findall(r"\b(\w+)\s*(?=[,}\]=]|$)", raw)
        elif kind in ("subscript", "subscript_expression"):  # handlers["paid"] = send_receipt
            right = n.child_by_field_name(fields[1] or "right")
            m = re.match(r"^(?:self\.|this\.)?(\w+)\[(.+)\]$", raw)
            if m and right is not None and right.type in _NAMES and right.end_byte - right.start_byte < 80:
                self._table(m[1], owner, {m[2].strip("\"'"): text(right)})
            return
        else:
            return
        value = n.child_by_field_name(fields[1]) if fields[1] and len(names) == 1 else None
        while value is not None and value.type == "expression_list" and value.named_child_count == 1:
            value = value.named_children[0]
        rhs = _squash(_without_arguments(text(value), 0 if self.lang.id == "rust" else 1), 160) if value is not None and value.end_byte - value.start_byte < 4000 else ""
        if self.lang.id == "go" and len(names) > 1 and kind == "expression_list" and fields[1] and (given := n.child_by_field_name(fields[1])) is not None and given.named_child_count == 1 and given.named_children[0].type == "call_expression":
            call = _squash(_without_arguments(text(given), 1), 140)
            for i, name in enumerate(names):
                if name != "_":
                    known[name] = None if name in known else f"{call}⟂{i}"
            return
        for name in names:
            if name in known:
                known[name] = None
            elif not rebinds:
                known[name] = rhs

    def _rust_binding(self, n: Node, t: str, owner: int) -> None:
        """Names bound by ``match``, ``if let``, ``for`` and closures. The linker works out their types from what is written here:

        ``x[]`` one item of x, ``x?`` the content of an Option or Result, ``Kind::One#0`` a part of a variant, ``!Item`` a stated type.
        """
        known = self.patterns.setdefault(owner, {})

        def bind(name: Node | None, rhs: str) -> None:
            while name is not None and name.type in ("ref_pattern", "mut_pattern", "reference_pattern", "captured_pattern") and name.named_children:
                name = name.named_children[-1]
            if name is not None and name.type in ("identifier", "shorthand_field_identifier", "field_identifier"):
                known[text(name)] = rhs if known.get(text(name), rhs) == rhs else ""

        def plain(v: Node | None) -> str:
            raw = re.sub(r"^(?:&\s*(?:mut\s+)?|\*)+", "", _squash(text(v)[:300], 200))
            raw = re.sub(r"(?:\.(?:as_ref|as_mut|as_deref|clone|borrow|borrow_mut|take)\(\))+$", "", raw)
            return raw if re.fullmatch(r"\w+(?:\.\w+)*", raw) else ""

        def items(v: Node | None) -> str:
            raw = re.sub(r"^(?:&(?:mut\b)?|\*)+", "", re.sub(r"\s+", "", text(v)[:600]))
            m = re.match(rf"^(\w+(?:\.\w+(?!\w*\())*)((?:\.(?:{_SAME_ITEMS})\((?:[^()]|\([^()]*\))*\))*)$", raw)
            return f"{m[1]}[]" if m else ""

        def pattern(p: Node | None, value: Node | None) -> None:
            while p is not None and p.type in ("match_pattern", "ref_pattern", "reference_pattern", "mut_pattern") and p.named_children:
                p = p.named_children[0] if p.type == "match_pattern" else p.named_children[-1]
            if p is None:
                return
            if p.type == "or_pattern":
                for c in p.named_children[:10]:
                    pattern(c, value)
            elif p.type == "tuple_struct_pattern":
                head = p.child_by_field_name("type")
                kind, parts = text(head), [c for c in p.named_children if c != head]
                if kind in ("Some", "Ok") and parts:
                    if whole := plain(value):
                        bind(parts[0], f"{whole}?")
                elif "::" in kind:
                    for i, c in enumerate(parts):
                        bind(c, f"{kind}#{i}")
            elif p.type == "struct_pattern" and "::" in (kind := text(p.child_by_field_name("type"))):
                for f in p.named_children:
                    if f.type == "field_pattern":
                        name = f.child_by_field_name("name") or (f.named_children[0] if f.named_children else None)
                        bind(f.child_by_field_name("pattern") or name, f"{kind}#{text(name)}")

        if t == "match_expression":
            for arm in (c for c in (n.child_by_field_name("body") or n).named_children if c.type == "match_arm"):
                pattern(arm.child_by_field_name("pattern"), n.child_by_field_name("value"))
        elif t in ("let_condition", "let_declaration"):
            pattern(n.child_by_field_name("pattern"), n.child_by_field_name("value"))
        elif t == "for_expression":
            if one := items(n.child_by_field_name("value")):
                bind(n.child_by_field_name("pattern"), one)
        else:
            box = n.child_by_field_name("parameters")
            given = list(box.named_children) if box is not None else []
            call = n.parent.parent if n.parent is not None and n.parent.type == "arguments" else None
            callee = call.child_by_field_name("function") if call is not None else None
            for c in given:
                if c.type == "parameter" and (typ := re.match(r"^(?:&\s*(?:mut\s+)?)?(?:\w+::)*([A-Z]\w*)", text(c.child_by_field_name("type")))):
                    bind(c.child_by_field_name("pattern"), f"!{typ[1]}")
            if len(given) == 1 and given[0].type != "parameter" and callee is not None and callee.type == "field_expression":
                source = callee.child_by_field_name("value")
                if re.search(r"\.\s*(?:iter|iter_mut|into_iter|drain)\(", text(source)[-400:]) and (one := items(source)):
                    bind(given[0], one)
                elif text(callee.child_by_field_name("field")) in ("map", "and_then", "map_or", "is_some_and", "inspect") and (whole := plain(source)):
                    bind(given[0], f"{whole}?")

    def _cpp_variable(self, n: Node, t: str, owner: int) -> None:
        """``std::vector<zoo::Pet> pets;`` and ``for (auto& p : pets)``."""
        typ = text(n.child_by_field_name("type"))[:200]
        for d in n.children_by_field_name("declarator"):
            mark = ""
            while d is not None and d.type not in ("identifier", "field_identifier"):
                mark += "*" if d.type == "pointer_declarator" else ""
                if d.type == "function_declarator" and "auto" in typ:
                    break
                d = d.child_by_field_name("declarator") or next((c for c in d.named_children if c.type == "identifier" or "declarator" in c.type), None)
            if d is None or d.type not in ("identifier", "field_identifier"):
                continue
            if re.search(r"\bauto\b", typ):
                source = re.sub(r"\s+", "", text(n.child_by_field_name("right"))[:200]) if t == "for_range_loop" else ""
                if re.fullmatch(r"\*?\w+(?:(?:\.|->)\w+)*", source):
                    self.patterns.setdefault(owner, {})[text(d)] = source.lstrip("*").replace("->", ".") + "[]"
            else:
                self.declared.setdefault(owner, {})[text(d)] = typ + mark

    def _loop(self, n: Node, t: str, owner: int) -> None:
        """``for order in orders``, ``orders.forEach(order => ...)``: a variable that holds one of many."""
        if t in ("for_statement", "for_in_statement", "for_in_clause", "foreach_statement", "enhanced_for_statement"):
            left, right = n.child_by_field_name("left") or n.child_by_field_name("name"), n.child_by_field_name("right") or n.child_by_field_name("value")
            if t == "foreach_statement" and right is None and n.named_child_count > 2:  # PHP
                left, right = n.named_children[1], n.named_children[0]
                left = left.named_children[-1] if left.type == "pair" else left
        else:
            call = n.parent if t in ("block", "do_block") else n.parent.parent if n.parent is not None else None
            callee = (call.child_by_field_name("method") or call.child_by_field_name("name") or call.child_by_field_name("function")) if call is not None else None
            if callee is None or callee.end_byte - callee.start_byte > 400 or re.split(r"\W", text(callee))[-1] not in _EACH_METHODS:
                return
            right = call.child_by_field_name("receiver") or call.child_by_field_name("object") or callee.child_by_field_name("object") or callee.child_by_field_name("expression")
            left = n.child_by_field_name("parameters") or n.child_by_field_name("parameter")
        if left is None or right is None or left.end_byte - left.start_byte > 80 or not (m := re.fullmatch(r"[(|$\s]*(\w+)[)|\s]*", text(left))):
            return
        known, rhs = self.each.setdefault(owner, {}), _squash(text(right)[:800], 160)
        known[m[1]] = rhs if known.get(m[1], rhs) == rhs else ""

    @staticmethod
    def _parameters_of(n: Node) -> set[str]:
        """The names that an unnamed function gives to what it receives. Inside it they mean nothing else."""
        box = n.child_by_field_name("parameters") or n.child_by_field_name("parameter") or next((c for c in n.named_children[:3] if "parameter" in c.type), None)
        if box is None and (d := n.child_by_field_name("declarator")) is not None:  # C++
            box = d.child_by_field_name("parameters")
        if box is None or box.end_byte - box.start_byte > 2000:
            return set()
        out, todo = set(), [box]
        while todo:
            c = todo.pop()
            if c.type in ("identifier", "simple_identifier", "shorthand_property_identifier_pattern"):
                out.add(text(c))
            elif (inner := c.child_by_field_name("name") or c.child_by_field_name("pattern") or c.child_by_field_name("left") or c.child_by_field_name("declarator") or (c.child_by_field_name("value") if c.type == "pair_pattern" else None)) is not None:
                todo += c.children_by_field_name("name") if c.type == "parameter_declaration" and c.child_by_field_name("name") is not None else [inner]
            elif "type" not in c.type and c.type not in ("annotation", "modifiers"):
                todo += c.named_children
        return out

    def _hide(self, ref: CallRef, hidden: frozenset[str]) -> CallRef:
        """Mark a call on such a parameter, and forget it as an argument: the linker would look for something of that name."""
        root = re.split(r"\W", ref.receiver.lstrip("$@&*("), maxsplit=1)[0] if ref.receiver else ref.name
        if root in hidden and ref.receiver:
            self.covered.append((ref, root))  # its type may be stated; that is known at the end
        elif root in hidden:
            ref.receiver = "…"
        if ref.args and any(re.split(r"\W", a, maxsplit=1)[0] in hidden for a in ref.args):
            ref.args = [a if re.split(r"\W", a, maxsplit=1)[0] not in hidden else "" for a in ref.args]
        return ref

    def _unnamed(self, n: Node, t: str, owner: int | None) -> None:
        box = n.child_by_field_name("left") if t == "for_in_clause" else n.child_by_field_name("parameters") or n.child_by_field_name("parameter") or \
            next((c for c in n.named_children[:2] if "parameter" in c.type), None)
        if box is not None and box.end_byte - box.start_byte < 400:
            raw = re.sub(r":\s*[\w.<>\[\]| ]+", "", text(box))
            self.inner.setdefault(owner, set()).update(re.findall(r"\b([A-Za-z_]\w*)\s*(?=[,)}\]=|]|$)", raw))

    def _table(self, name: str, owner: int | None, items: dict[str, str]) -> None:
        for t in self.out.tables:
            if t["name"] == name and t["owner"] == owner:
                t["items"].update(items)
                return
        if len(self.out.tables) < 100:
            self.out.tables.append({"name": name, "owner": owner, "items": items})

    def _function_table(self, n: Node, owner: int | None) -> None:
        """A dictionary, object or list whose values are names: possibly functions to be called later."""
        items: dict[str, str] = {}
        for i, c in enumerate(n.named_children[:80]):
            if c.type in ("pair", "keyed_element"):
                k, v = c.child_by_field_name("key"), c.child_by_field_name("value")
                if v is not None and v.type == "literal_element" and v.named_child_count == 1:
                    v = v.named_children[0]
                if k is not None and v is not None and v.type in _NAMES and v.end_byte - v.start_byte < 80:
                    items[text(k)[:80].strip("\"'`:")] = text(v)
            elif c.type == "shorthand_property_identifier":
                items[text(c)] = text(c)
            elif n.type in ("list", "array") and c.type == "identifier":
                items[str(i)] = text(c)
        p = n.parent
        if self.is_js and p is not None and p.type == "assignment_expression" and text(p.child_by_field_name("left"))[:20] in ("module.exports", "exports"):
            for c in n.named_children[:80]:
                if c.type == "spread_element" and c.named_children and c.named_children[0].type == "identifier":  # module.exports = { ...others }
                    self.spread.append((text(c.named_children[0]), c.start_point[0] + 1))
        if not items:
            return
        while p is not None and p.type in ("expression_list", "composite_literal", "as_expression", "satisfies_expression"):
            p = p.parent
        left = (p.child_by_field_name("left") or p.child_by_field_name("name")) if p is not None else None
        if left is None or left.end_byte - left.start_byte > 80:
            return
        raw = text(left)
        if self.is_js and raw in ("module.exports", "exports"):
            self.out.exports.update(items)
        elif m := re.match(r"^(?:self\.|this\.)?(\w+)$", raw):
            self._table(m[1], owner, items)

    # -- walk ------------------------------------------------------------
    def run(self, tree: Tree) -> ParsedFile:
        out, root = self.out, tree.root_node
        out.parsed, out.has_errors = True, root.has_error
        if out.has_errors and self.lang.id == "html":
            whole = self.src.lower()
            if self.templated or any((b"<" + tag in whole) != (b"</" + tag in whole) for tag in (b"html", b"body")):
                out.has_errors, out.note = False, "Template fragment: some tags are opened or closed in another file"
        if self.lang.id == "python":
            out.doc = self._doc(root)
        else:
            lead = []
            for c in root.children:
                if c.type in _COMMENTS:
                    lead.append(text(c))
                elif c.type not in ("php_tag",):
                    break
            out.doc = _clean_comment("\n".join(lead))[:1500] if lead else ""
        call_types = set(self.lang.calls)
        interesting = bool(call_types)
        nothing: frozenset[str] = frozenset()
        # node, function or class around it, its parent, depth, names that parameters of unnamed functions around it take
        stack: list[tuple[Node, int | None, Node, int, frozenset[str]]] = [(root, None, root, 0, nothing)]
        budget = MAX_NODES
        while stack:
            n, owner, parent, depth, hidden = stack.pop()
            budget -= 1
            if budget < 0:
                out.note = f"Very large file: only the part up to line {n.start_point[0] + 1:,} was analysed"
                break
            t = n.type
            if n.is_named and n is not root:
                if self.is_js and t == "export_statement":
                    self._js_export(n)
                if self.importer and (refs := self.importer(n)):
                    out.imports.extend(refs)
                    if t not in ("mod_item", "call_expression", "call", "export_statement"):
                        continue
                if t in ("package_header", "package_declaration", "package_clause", "namespace_definition",
                         "file_scoped_namespace_declaration", "namespace_declaration") and not out.package:
                    nm = n.child_by_field_name("name")
                    out.package = text(nm) if nm is not None else re.sub(r"^\s*package\s+|;", "", text(n)).strip()
                idx = self.symbol(n, owner)
                if idx is not None:
                    owner = idx
                elif owner is not None and t in ("global_statement", "nonlocal_statement"):
                    self.global_names.setdefault(owner, set()).update(re.findall(r"\w+", text(n))[1:])
                elif owner is not None and (fields := _LOCALS.get(t)) and out.symbols[owner].kind in FUNCTION_KINDS:
                    self._local(n, fields, owner)
                elif owner is None and interesting and self.lang.id == "python" and t in ("for_statement", "as_pattern", "named_expression"):  # it takes a name of the whole file
                    left = n.child_by_field_name(_LOCALS[t][0])
                    self.inner.setdefault(None, set()).update(re.findall(r"\w+", text(left)) if left is not None and left.end_byte - left.start_byte < 80 else ())
                elif t == "for_in_clause" and interesting:
                    self._unnamed(n, t, owner)
                if interesting and (t in _UNNAMED and t != "for_in_clause" or t == "block" and self.lang.id == "ruby"):
                    hidden |= self._parameters_of(n)
                if owner is not None and self.lang.id == "cpp" and t in ("declaration", "for_range_loop") and out.symbols[owner].kind in FUNCTION_KINDS:
                    self._cpp_variable(n, t, owner)
                if owner is not None and self.lang.id == "rust" and t in _RUST_BINDS and out.symbols[owner].kind in FUNCTION_KINDS:
                    self._rust_binding(n, t, owner)
                if owner is not None and interesting and (t in _LOOPS or t in _UNNAMED or t == "block" and self.lang.id == "ruby"):
                    self._loop(n, t, owner)
                if interesting and t in ("dictionary", "object", "literal_value", "hash", "list", "array") and n.named_child_count:
                    self._function_table(n, owner)
                if self.is_js and t == "assignment_expression":
                    self._js_common_export(n)
                if t == "token_tree" and self.lang.id == "rust":
                    self._macro_calls(n, owner)
                elif t in ("method_reference", "callable_reference") and (m := re.match(r"^([\w.]*)::(\w+)$", text(n)[:200])):
                    out.calls.append(CallRef(m[2], n.start_point[0] + 1, m[1], owner, "methodref", via="."))
                if t == "decorator":
                    self._decorator_use(n, owner)
                if t in call_types:
                    if (ref := self.call(n, owner)) and parent.type != "decorator":  # @app.route("/") is recorded as a decorator
                        out.calls.append(self._hide(ref, hidden) if hidden else ref)
                elif interesting and self.lang.id == "python" and t == "identifier" and parent.type in _IN_COMPREHENSION and self._bound_by_comprehension(n, text(n)):
                    pass  # [use(total) for total in xs]
                elif interesting and not (hidden and n.end_byte - n.start_byte < 80 and text(n) in hidden):
                    self._reference(n, t, owner, parent)
            if n.named_child_count or t in ("string",):
                if depth >= MAX_DEPTH:
                    out.note = out.note or f"Code nested more than {MAX_DEPTH} levels deep was not analysed"
                    continue
                kids = children_of(n)
                if self.window and n.end_point[0] - n.start_point[0] > 40:
                    kids = [c for c in kids if c.end_point[0] + 1 >= self.window[0] and c.start_point[0] < self.window[1]]
                if self.lang.id == "dart":
                    self._dart_children(kids, owner, stack, n, depth + 1, hidden)
                else:
                    stack.extend((c, owner, n, depth + 1, hidden) for c in reversed(kids))
        if not self.window or self.lang.id not in ("json", "yaml", "css", "html", "markdown", "toml"):
            self._data_symbols(root)
        self._tidy()
        frameworks.finish(out, self.src, root)
        return out

    def _js_export(self, n: Node) -> None:
        v = n.child_by_field_name("value")
        if v is not None and v.type == "identifier":
            self.out.default_export = text(v)
        elif v is not None and v.type == "call_expression":  # export default connect(...)(App), memo(App)
            if inner := re.findall(r"[(\s,]([A-Z]\w+)(?=\)+$)", re.sub(r"\s+", "", text(v)[-120:])):
                self.out.default_export = inner[-1]
        if n.child_by_field_name("source") is None:
            for spec in (x for c in n.named_children if c.type == "export_clause" for x in c.named_children if x.type == "export_specifier"):
                local = text(spec.child_by_field_name("name"))
                self.out.exports[text(spec.child_by_field_name("alias")) or local] = local

    def _js_common_export(self, n: Node) -> None:
        """``module.exports = X``. Objects are handled where the object is read."""
        left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
        if left is None or left.end_byte - left.start_byte > 14 or text(left) not in ("module.exports", "exports"):
            return
        while right is not None and right.type == "assignment_expression":  # exports = module.exports = create
            right = right.child_by_field_name("right")
        p = n.parent
        if p is not None and p.type == "variable_declarator":  # var app = exports = module.exports = {}
            self.out.exports["default"] = text(p.child_by_field_name("name"))
        elif right is not None and right.type == "identifier":
            self.out.exports["default"] = text(right)
        elif right is not None and right.type == "new_expression":
            self.out.exports["default"] = text(right.child_by_field_name("constructor"))[:80]

    def _decorator_use(self, n: Node, owner: int | None) -> None:
        """A decorator that is defined in this repository runs whenever the decorated function does."""
        inner = n.named_children[0] if n.named_children else None
        if inner is not None and inner.type in ("call", "call_expression"):
            inner = inner.child_by_field_name("function")
        if m := re.match(r"^((?:[\w$]+\.)*)([\w$]+)$", text(inner)[:200]):
            line = n.start_point[0] + 1
            self.pending.append((len(self.out.calls), n.start_point[0] + 1))
            self.out.calls.append(CallRef(m[2], line, m[1].rstrip("."), owner, "decorator"))

    def _tidy(self) -> None:
        """Order calls, drop duplicate references and record locally visible types."""
        out = self.out
        if self.pending:
            first = {}  # line a declaration starts on, decorators included -> symbol
            for k, s in enumerate(out.symbols):
                for ln in range(s.start_line, min(s.name_line, s.start_line + 40) + 1):
                    first.setdefault(ln, k)
            for i, line in self.pending:
                out.calls[i].caller = next((first[ln] for ln in range(line, line + 12) if ln in first and out.symbols[first[ln]].kind != "variable"), out.calls[i].caller)
        for c in out.calls:  # a name that is only handed on can be a local one as well
            if c.caller is not None:
                self.mentioned.setdefault(c.caller, set()).update((c.name,) if c.kind in ("ref", "event") else (re.split(r"\W", a, maxsplit=1)[0] for a in c.args if a))
        called = {(c.name, c.line) for c in out.calls if c.kind not in ("ref", "event", "type")}
        seen, keep = set(), []
        for c in sorted(out.calls, key=lambda c: c.line):
            if c.kind in ("ref", "type"):
                if (c.name, c.line) in called or (c.name, c.receiver, c.caller, c.kind) in seen:
                    continue
                seen.add((c.name, c.receiver, c.caller, c.kind))
            keep.append(c)
        out.calls = keep
        for c in out.calls:
            if c.caller is not None and c.receiver and PARENT.match(c.receiver) and out.symbols[c.caller].name == c.name:
                out.symbols[c.caller].meta["passes_on"] = True  # to the version of its base class
        used: dict[int, set[str]] = {}  # function -> names it calls, or calls something on
        self.touched: dict[int, set[str]] = {}  # the same for loop variables, also where another function could mean the name
        direct: dict[int, set[str]] = {}  # function -> names it calls themselves
        for c in out.calls:
            if c.caller is not None and c.kind in ("call", "indirect"):
                if self.each:
                    self.touched.setdefault(c.caller, set()).update((re.split(r"\W", c.receiver.lstrip("…$@&*("), maxsplit=1)[0], *c.args[:1]))
                if not c.receiver:
                    direct.setdefault(c.caller, set()).add(c.name)
                elif c.name in _INVOKES.get(self.lang.id, ()) and re.fullmatch(r"\$?\w+", c.receiver):
                    direct.setdefault(c.caller, set()).add(c.receiver.lstrip("$"))
                if c.args and c.receiver and c.name.lower() in GIVEN:
                    used.setdefault(c.caller, set()).add(c.args[0])
                used.setdefault(c.caller, set()).add(re.split(r"\W", c.receiver.lstrip("$@&*("), maxsplit=1)[0] or c.name)
        for name, line in self.spread:
            if came := next((i for i in out.imports if i.aliases.get(name) == "*"), None):
                out.imports.append(ImportRef(came.module, [], {}, line, "reexport"))
        visible = {s.name for s in out.symbols if s.parent is None} | {k for i in out.imports for k in i.aliases}
        out.inner = sorted(self.inner.get(None, set()) & visible)
        lines = frameworks.scannable(self.src)
        for i, s in enumerate(out.symbols):
            if s.kind in ("variable", "key", "heading", "selector", "element"):
                continue
            self._types(i, s, lines)
            if s.kind in FUNCTION_KINDS and (i in used or i in self.mentioned):
                self._scope(i, s, used.get(i, set()), visible, direct.get(i, set()))
        for ref, root in self.covered:
            stated = out.symbols[ref.caller].meta.get("types", {}) if ref.caller is not None else {}
            if root in visible and root not in stated and root not in self.patterns.get(ref.caller, {}) and ref.receiver[:1] != "…":
                ref.receiver = f"…{ref.receiver}"
        classes.describe(out, self.src[:4_000_000].decode("utf-8", "replace").splitlines(), self.locals)
        for i, given in self.declared.items():
            s, types = out.symbols[i], dict(out.symbols[i].meta.get("types", {}))
            for name, raw in list(given.items())[:60]:
                if plain := re.fullmatch(r"(?:const\s+|struct\s+)*(?:\w+::)*([A-Za-z_]\w*)(?:<.*>)?\s*[*&]*", raw):
                    if "std::" not in raw and plain[1] not in _GO_PLAIN | {"double", "float", "char", "long", "short", "unsigned", "size_t", "void", "auto"}:
                        types[name] = plain[1]
            s.meta["types"], s.meta["declared"] = types, {k: v for k, v in list(given.items())[:60] if "<" in v}
            s.meta["sure"] = sorted(set(s.meta.get("sure", ())) | {k for k in types if k in given})
            for key in ("types", "declared", "sure"):
                if not s.meta[key]:
                    del s.meta[key]
        for i, bound in self.patterns.items():
            known = out.symbols[i].meta.get("types", {})
            if more := {name: f"={rhs}" for name, rhs in bound.items() if rhs and name not in known and self.locals.get(i, {}).get(name, "") == ""}:
                out.symbols[i].meta["types"] = known | more

    def _scope(self, i: int, s: Symbol, used: set[str], visible: set[str], direct: set[str]) -> None:
        """Which names are local here, and what the called ones stand for."""
        local = {k: v for k, v in self.locals.get(i, {}).items() if not (v and re.match(r"(?:await\s+)?(?:require|import|(?:\w+\.)?import_module)\(\s*[\"']", v))}  # those are imports
        params = {name for p in s.params for name in (re.findall(r"\b(\w+)\s*(?=[,}\]=]|$)", p) if p[:1] in "{[" else re.split(r"\W", p.lstrip("(*&$."), maxsplit=1)[:1])}
        bound = params | {k for k in local if k[0] != "."} | self.patterns.get(i, {}).keys()
        if shadows := sorted((bound - self.global_names.get(i, set())) & visible & (used | self.mentioned.get(i, set()))):
            s.meta["shadows"] = shadows
        if maybe := sorted(self.inner.get(i, set()) & visible & used):
            s.meta["maybe"] = maybe
        if calls := sorted(params & (direct - {""})):
            s.meta["calls_params"] = calls
        if each := {k: local.get(v) or v for k, v in self.each.get(i, {}).items() if v and k in self.touched.get(i, ())}:
            s.meta["each"] = dict(list(each.items())[:20])
        if alias := {k: v for k, v in local.items() if v and (k in used or self.lang.id == "go" and k in self.mentioned.get(i, ())) and k not in params and ("⟂" in v or not (_MADE_GO if self.lang.id == "go" else _MADE).match(v))}:
            s.meta["alias"] = dict(list(alias.items())[:20])

    def _types(self, i: int, s: Symbol, lines: list[str]) -> None:
        """Types that the source states. ``sure`` lists names whose type cannot have changed before they are used."""
        lid, header, func, local = self.lang.id, s.signature, s.kind in FUNCTION_KINDS, self.locals.get(i, {})
        static = lid in _STATIC
        types = {m[1]: m[2] for m in re.finditer(r"\b(\w+)\??\s*:\s*(?:Annotated\[|Optional\[|&(?:mut )?|dyn |impl )*([A-Z]\w+)", header)}
        types |= {m[2]: m[1] for m in re.finditer(r"\b([A-Z]\w+)(?:<[^>]*>)?[\s*&]+\$?(\w+)\s*[,)=]", header)}
        if lid == "go":
            types |= {m[1]: m[2] for m in re.finditer(r"\b(\w+)\s+\*?(?:\w+\.)?(\w+)[,)]", header) if m[2] not in _GO_PLAIN and m[1] != "func"}
        declared, sure = dict(types), set(types) if static else set()
        made: set[str] = set()  # names that hold an object created right here, so its class is known exactly
        body = "\n".join(ln for ln in lines[s.start_line - 1: min(s.end_line, s.start_line + 400)] if ln)
        if func:
            for name, rhs in local.items():
                if lid == "cpp" and rhs and (m := re.match(r"(?:std::)?make_(?:unique|shared)<\s*(?:\w+::)*(\w+)", rhs)):
                    types.setdefault(name, m[1])
                    sure.add(name)
                    continue
                if rhs and "⟂" not in rhs and (m := (_MADE_GO if lid == "go" else _MADE).match(rhs)):  # a leading dot marks a field, which is not the local variable of that name
                    types.setdefault(name, m[1])
                    if name not in declared:
                        sure.add(name)
                        if name[0] != "." and ")." not in rhs:
                            made.add(name)
                elif name[0] == "." and rhs in declared:  # self.repo = repo, where the parameter is typed
                    types.setdefault(name, declared[rhs])
                    if static:
                        sure.add(name)
            many = {m[2 if flip else 1]: m[1 if flip else 2] for rx, flip in _ELEMENT for m in rx.finditer(header)}
            for m in _EACH.finditer(body) if many else ():
                item, coll = (g for g in m.groups() if g)
                if coll in many:
                    types.setdefault(item, many[coll])
                    if static:
                        sure.add(item)
        for m in re.finditer(r"(?<![.\w>])(\w+)\s*(?::=|=)\s*(?:await\s+)?&?(?:new\s+)?(?:\w+\.)?([A-Z]\w+)\s*(?:\.new\b|[({])", body) if lid != "go" else re.finditer(r"(?<![.\w])(\w+)\s*:?=\s*&?(?:\w+\.)?([A-Z]\w+)\s*\{", body):
            types.setdefault(m[1], m[2])
        found: list[tuple[str, str]] = []
        if rx := _LOCAL_TYPES.get(lid):
            found += [(m[2], m[1]) for m in rx.finditer(body)]
        elif static and lid != "php":
            found += [(m[1], m[2]) for m in _LOCAL_TYPES_AFTER.finditer(body)]
        if func and (lid == "go" or self.is_js):  # parameters of unnamed functions: func(c *Context), (item: Item) =>
            rx = r"\bfunc\((\w+)\s+\*?(?:\w+\.)?([A-Z]\w+)[,)]" if lid == "go" else r"[(,]\s*(\w+)\s*:\s*([A-Z]\w+)\s*[,)]"
            found += [(m[1], m[2]) for m in re.finditer(rx, body)]
        found += [(m[1], m[2]) for m in _INJECTED.finditer(body)] if self.is_js else []
        if not func:
            found += [(m[2] or m[3], m[1] or m[4]) for m in _FIELD.finditer(body)]
            if lid == "go":
                found += [(m[1], m[2]) for m in _GO_FIELD.finditer(body)]
            elif lid in ("rust", "typescript", "tsx", "python"):
                found += [(m[1], m[2]) for m in _PLAIN_FIELD.finditer(body)]
        for name, typ in found:
            if name not in types:
                types[name] = typ
                if static:
                    sure.add(name)
            elif types[name] != typ:
                sure.discard(name)
        if types:
            s.meta["types"] = dict(list(types.items())[:60])
            if steady := sorted(k for k in sure if k in s.meta["types"] and local.get(k, "") is not None):
                s.meta["sure"] = steady
                if exact := [k for k in steady if k in made]:
                    s.meta["made"] = exact
        if func and (given := re.findall(r"\breturn\s+(?:new\s+|&)?(?:\w+\.)?([A-Z]\w*[a-z]\w*)\s*[({]", body)) and len(set(given)) == 1 and len(re.findall(r"\breturn\b", body)) == len(given):
            s.meta["makes"] = given[0]

    def _dart_children(self, kids: list[Node], owner: int | None, stack: list, parent: Node, depth: int, hidden: frozenset[str]) -> None:
        """Dart splits a function's signature and body into siblings; join them again."""
        items, last = [], None
        for c in kids:
            sig = c if c.type == "function_signature" else next((x for x in c.children if x.type == "function_signature"), None) \
                if c.type == "method_signature" else None
            if sig is not None:
                last = self.symbol(sig, owner)
                continue
            if c.type == "function_body" and last is not None:
                self.out.symbols[last].end_line = c.end_point[0] + 1
                items.append((c, last, parent, depth, hidden))
                last = None
                continue
            items.append((c, owner, parent, depth, hidden))
        stack.extend(reversed(items))

    def _macro_calls(self, n: Node, owner: int | None) -> None:
        """Rust leaves the inside of a macro as loose tokens: find ``path::name(...)`` and ``value.name(...)`` in them."""
        kids = children_of(n)
        for i, c in enumerate(kids[:-1]):
            if c.type != "identifier" or kids[i + 1].type != "token_tree" or self.src[kids[i + 1].start_byte: kids[i + 1].start_byte + 1] != b"(":
                continue
            j = i
            while j >= 2 and text(kids[j - 1]) in (".", "::") and (kids[j - 2].type in ("identifier", "self", "crate", "super") or kids[j - 2].type == "token_tree" and j >= 3):
                j -= 3 if kids[j - 2].type == "token_tree" else 2
            via = text(kids[i - 1]) if j < i else ""
            recv = self.src[kids[j].start_byte: kids[i - 1].start_byte].decode("utf-8", "replace") if via else ""
            if j < i or text(c)[:1].islower():
                inside = [x for x in kids[i + 1].children[1:-1]]
                argc = 0 if not inside else 1 + sum(text(x) == "," for x in inside)
                self.out.calls.append(CallRef(text(c), c.start_point[0] + 1, _squash(recv, 80), owner, "call", argc=argc, via=via))

    def _reference(self, n: Node, t: str, owner: int | None, p: Node) -> None:
        line = n.start_point[0] + 1
        if t == "identifier" and self.lang.id == "ruby":  # a method without arguments looks like a variable; linking knows the variables
            if owner is not None and self.out.symbols[owner].kind in FUNCTION_KINDS and (p.type in _RUBY_VALUES or p.type == "call" and p.child_by_field_name("receiver") == n or p.type == "assignment" and p.child_by_field_name("right") == n):
                if any(re.match(r"[*&]*(\w*)", x)[1] == text(n) for x in self.out.symbols[owner].params):
                    return
                self.out.calls.append(CallRef(text(n), line, "", owner, "call", argc=0))
        elif t in ("identifier", "type_identifier", "constant", "simple_identifier", "name"):
            raw = text(n)
            if p.type == "jsx_expression" and p.parent is not None and p.parent.type == "jsx_attribute":
                attr = text(p.parent.named_children[0])
                self.out.calls.append(CallRef(raw, line, "", owner, "event" if attr.startswith("on") else "ref", attr))
            elif p.type != "decorator" and (p.type in _ARG_PARENTS or raw[:1].isupper() and len(raw) > 2 and p.type not in ("import_specifier", "class_definition")):
                if owner is None or raw != self.out.symbols[owner].name:
                    typed = t == "type_identifier" or p.type in _TYPE_PARENTS or raw[:1].isupper() and p.child_by_field_name("type") == n
                    before = _QUALIFIER.search(self.src[max(0, n.start_byte - 120): n.start_byte].decode("utf-8", "replace"))
                    self.out.calls.append(CallRef(raw, line, before[1] if before else "", owner, "type" if typed or p.type not in _ARG_PARENTS else "ref", via=before[2] if before else ""))
        elif t in ("string", "template_string", "string_literal", "interpreted_string_literal", "raw_string_literal", "string_content"):
            if n.end_byte - n.start_byte <= 12 or p.type == "string":
                return
            raw = text(n)[:MAX_SQL]
            if looks_like_sql(raw):
                found = dict.fromkeys((m[3], "writes" if m[1] or m[2].upper() in ("INTO", "UPDATE") else "reads") for m in _SQL.finditer(raw))
                for table, how in found:
                    self.out.calls.append(CallRef(table, line, how, owner, "sql", _squash(raw.strip("\"'`"), 160)))

    def _data_symbols(self, root: Node) -> None:
        """Outline entries for configuration and document formats."""
        lid = self.lang.id
        add = lambda n, name, kind, parent=None: self.add(n, _squash(name, 120), kind, parent, sig=_squash(text(n).split("\n", 1)[0], 120))  # noqa: E731
        if lid in ("json", "yaml", "toml", "terraform", "hcl", "dockerfile", "css", "markdown", "html"):
            stack = [(root, 0, None, 0)]
            budget = MAX_NODES
            while stack and (budget := budget - 1) > 0:
                n, depth, parent, level = stack.pop()
                t, idx = n.type, None
                if lid == "json" and t == "pair" and depth < 2 or lid == "yaml" and t == "block_mapping_pair" and depth < 2:
                    idx, depth = add(n, text(n.child_by_field_name("key")).strip("\"'"), "key", parent), depth + 1
                elif lid == "json" and t == "pair" or lid == "yaml" and t == "block_mapping_pair":
                    continue
                elif lid == "toml" and t in ("table", "table_array_element"):
                    idx = add(n, text(n.named_children[0]) if n.named_children else "table", "section")
                elif lid == "toml" and t == "pair":
                    idx = add(n, text(n.named_children[0]), "key", parent)
                elif lid in ("terraform", "hcl") and t == "block" and depth == 0:
                    parts = [text(c).strip('"') for c in n.named_children if c.type in ("identifier", "string_lit")]
                    idx, depth = add(n, ".".join(parts), "block"), 1
                elif lid == "dockerfile" and t == "from_instruction":
                    alias = n.child_by_field_name("as")
                    add(n, text(alias) if alias is not None else text(n.named_children[0]), "stage")
                elif lid == "css" and t == "rule_set":
                    add(n, text(n.named_children[0]), "selector")
                    continue
                elif lid == "markdown" and t in ("atx_heading", "setext_heading"):
                    add(n, text(n).strip("# \n=-"), "heading")
                elif lid == "html" and t in ("start_tag", "self_closing_tag") and (m := re.search(r"\bid\s*=\s*[\"']([^\"']+)", text(n))):
                    add(n.parent if n.parent is not None and n.parent.type == "element" else n, "#" + m[1], "element")
                if level < MAX_DEPTH:
                    stack.extend((c, depth, idx if idx is not None else parent, level + 1) for c in reversed(children_of(n)) if c.is_named)


def symbols_between(language: str, source: bytes, tree: Tree, start: int, end: int) -> list[Symbol]:
    """The definitions around some lines, from a tree that is already parsed. Costs no more than those lines need."""
    lang = BY_ID.get(language)
    try:
        return Extractor(lang, source, (start, end)).run(tree).symbols if lang else []
    except Exception:  # noqa: BLE001 - an explanation without names is better than none
        return []


_TYPED = re.compile(rb"@flow|\bimport type\b|\btype \w+ =|^\s+(?:props|state): |\w\??: (?:\?|string|number|boolean|any|Object|Array<)", re.M)


def _faults(tree: Tree) -> int:
    count, stack, left = 0, [tree.root_node], 20_000
    while stack and left:
        n, left = stack.pop(), left - 1
        count += n.type == "ERROR" or n.is_missing
        stack.extend(c for c in n.children if c.has_error)
    return count


def _with_scripts(out: ParsedFile, source: bytes) -> None:
    """Add what the scripts inside a page define, call and request. Their lines are those of the page."""
    scripts = [b for b in components.blocks(source) if b.kind == "script" and b.end - b.start > 20 and "src=" not in b.attributes and not re.search(r"type\s*=\s*[\"'](?!module|text/javascript|text/babel)", b.attributes)]
    if not scripts:
        return
    js = parse_source("javascript", components._only(source, scripts))
    shift = len(out.symbols)
    if any(s.meta.get("jinja") for s in out.symbols) or shift > 20_000:
        return
    for s in js.symbols:
        s.parent = s.parent + shift if s.parent is not None else None
    for box, keys in ((js.calls, ("caller",)), (js.http_calls, ("caller",)), (js.endpoints, ("symbol",))):
        for x in box:
            for key in keys:
                if getattr(x, key) is not None:
                    setattr(x, key, getattr(x, key) + shift)
    for box in (js.wires, js.channels):
        for x in box:
            for key in ("symbol", "caller"):
                if isinstance(x.get(key), int):
                    x[key] += shift
    out.symbols += js.symbols
    out.calls += js.calls
    out.http_calls += js.http_calls
    out.wires += [w for w in js.wires if w["kind"] in ("passes", "asks", "client", "document")]
    out.channels += js.channels


def parse_source(language: str | None, source: bytes) -> ParsedFile:
    """Parse one file. Never raises for bad input: failures are recorded on the result."""
    lang = BY_ID.get(language or "")
    if lang is None:
        return ParsedFile(language=language or "unknown", note="Unrecognised file type")
    if lang.id == "env":
        out = ParsedFile(language="env")
        for i, ln in enumerate(source.decode("utf-8", "replace").splitlines(), 1):
            if m := re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=", ln):
                out.symbols.append(Symbol(m[1], "variable", i, i, signature=m[1], name_line=i))
        return out
    if lang.grammar is None:
        out = ParsedFile(language=lang.id, note="No grammar: shown as text")
        if lang.id == "ini":
            configuring.properties(out, source[:200_000].decode("utf-8", "replace"))
        return out
    if len(source) > MAX_PARSE_BYTES:
        return ParsedFile(language=lang.id, note=f"Larger than {MAX_PARSE_BYTES // 1_000_000} MB: not parsed")
    if lang.id in components.LANGUAGES:
        out = parse_source(*components.unwrap(lang.id, source))
        try:
            return components.finish(lang.id, source, out)
        except Exception as exc:  # what the script said is still true
            out.note = f"The template was not analysed: {type(exc).__name__}"
            return out
    try:
        clean = neutralise(lang.id, source)
        tree = parse_bytes(lang.grammar, clean)
        if own := {"elixir": elixir.read, "solidity": solidity.read}.get(lang.id):
            out = own(source, tree.root_node)
            frameworks.finish(out, source, tree.root_node)
            return out
        used = lang
        if lang.id in ("javascript", "jsx") and tree.root_node.has_error and clean is source and len(source) < 400_000 and _TYPED.search(source):
            typed = parse_bytes("tsx", source)  # Flow writes types into .js files
            if not typed.root_node.has_error or _faults(typed) < _faults(tree):
                tree, used = typed, BY_ID["tsx"]
        ex = Extractor(used, source)
        ex.templated = clean is not source
        out = ex.run(tree)
        out.language = lang.id
        if lang.id == "html" and b"<script" in source:
            _with_scripts(out, source)
        if lang.id == "scss":
            styles.finish(source, out)
        elif lang.id == "html" and (shown := pages.tags(source.decode("utf-8", "replace"))):
            out.wires.append({"kind": "tags", "line": 1, "tags": shown})
        if source[:2] == b"#!" and out.calls:
            out.flags.append("runs_itself")
        return out
    except Exception as exc:  # a malformed file must not stop a repository from indexing
        return ParsedFile(language=lang.id, note=f"Parser failed: {type(exc).__name__}: {exc}"[:200])

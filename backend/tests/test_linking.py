"""Who calls whom: each test is a small repository that exposes one way of getting it wrong."""

from __future__ import annotations

import posixpath
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from codescope.intel.explain import explain_selection
from codescope.intel.languages import detect
from codescope.intel.linking import link
from codescope.intel.parsing import parse_source

CONFIG = {"go.mod", "package.json", "tsconfig.json", "Cargo.toml", "pyproject.toml"}


class Graph:
    def __init__(self, files: dict[str, str]):
        self.files = {p: parse_source(x.id, s.encode()) for p, s in files.items() if (x := detect(p, s.encode()))}
        self.linked = link(self.files, {p: s for p, s in files.items() if posixpath.basename(p) in CONFIG})

    def name(self, ref) -> str:
        if ref is None:
            return ""
        symbols = self.files[ref[0]].symbols
        s = symbols[ref[1]]
        owner = symbols[s.parent].name if s.parent is not None else s.meta.get("owner", "")
        return f"{owner}.{s.name}" if owner else s.name

    def to(self, src: str, kind: str = "calls") -> dict[str, float]:
        """Targets reached from a symbol: "file:name" -> confidence."""
        return {f"{e.dst_file}:{self.name(e.dst_symbol)}": e.confidence for e in self.linked.edges if e.kind == kind and self.name(e.src_symbol) == src}

    def imports(self, path: str) -> dict[str, float]:
        return {e.dst_file: e.confidence for e in self.linked.edges if e.kind == "imports" and e.src_file == path}


# ---- imports -----------------------------------------------------------------------------------
@pytest.mark.parametrize("marker", ["pyproject.toml", "setup.py", "setup.cfg"])
@pytest.mark.parametrize("root", ["", "libs/shop/"])
def test_python_packages_under_src_are_found(marker, root):
    g = Graph({f"{root}{marker}": "", f"{root}src/shop/__init__.py": "from .app import App\n", f"{root}src/shop/app.py": "class App:\n    def run(self): pass\n",
               f"{root}tests/test_app.py": "from shop import App\nimport shop.app\n\ndef test_it():\n    App().run()\n"})
    assert g.imports(f"{root}tests/test_app.py") == {f"{root}src/shop/__init__.py": 1.0, f"{root}src/shop/app.py": 1.0}
    assert g.to("test_it")[f"{root}src/shop/app.py:App"] >= 0.9


def test_standard_library_is_not_a_neighbour_inside_a_package():
    g = Graph({"pyproject.toml": "", "src/web/__init__.py": "", "src/web/typing.py": "x = 1\n", "src/web/json/__init__.py": "def dumps(x): pass\n", "src/web/helpers.py": "def a(): pass\n",
               "src/web/app.py": "import typing\nimport json\nimport helpers\nfrom .json import dumps as own\n\ndef go():\n    json.dumps(1)\n\ndef mine():\n    own(1)\n"})
    assert g.imports("src/web/app.py") == {"src/web/json/__init__.py": 1.0}
    assert g.to("go") == {} and g.to("mine") == {"src/web/json/__init__.py:dumps": 1.0}


def test_a_script_sees_the_files_beside_it():
    g = Graph({"tools/run.py": "import helpers\nimport queue\nhelpers.go()\n", "tools/helpers.py": "def go(): pass\n", "tools/queue.py": ""})
    assert g.imports("tools/run.py") == {"tools/helpers.py": 1.0, "tools/queue.py": 0.95}


def test_own_module_named_like_the_standard_library_is_only_likely():
    g = Graph({"pyproject.toml": "", "calendar.py": "def day(): pass\n", "app/__init__.py": "", "app/main.py": "import calendar\n"})
    assert g.imports("app/main.py") == {"calendar.py": 0.7}


def test_two_packages_with_one_name_are_not_verified():
    files = {f"{x}/pyproject.toml": "" for x in "ab"} | {f"{x}/src/core/__init__.py": "def f(): pass\n" for x in "ab"}
    g = Graph(files | {"jobs/run.py": "from core import f\n\ndef go():\n    f()\n", "a/tests/test_core.py": "from core import f\n\ndef test_f():\n    f()\n"})
    assert max(g.imports("jobs/run.py").values()) < 0.9
    assert g.to("test_f") == {"a/src/core/__init__.py:f": 1.0}


def test_name_imported_in_both_branches_is_not_verified():
    g = Graph({"a.py": "def f(): pass\n", "b.py": "def f(): pass\n", "c.py": "def load(): pass\n",
               "main.py": "try:\n    from a import f\nexcept ImportError:\n    from b import f\ntry:\n    from fast import load\nexcept ImportError:\n    from c import load\n\ndef go():\n    f()\n    load()\n"})
    got = g.to("go")
    assert set(got) == {"a.py:f", "c.py:load"} and max(got.values()) < 0.9


# ---- names that are hidden ---------------------------------------------------------------------
HIDDEN = {
    "python parameter": ("m.py", "def clean(x): pass\n\ndef go(clean):\n    clean(1)\n"),
    "python local": ("m.py", "def clean(x): pass\n\ndef go(c):\n    clean = c.wash\n    clean(1)\n"),
    "python loop": ("m.py", "def clean(x): pass\n\ndef go(c):\n    for clean in c:\n        clean(1)\n"),
    "python with": ("m.py", "def clean(x): pass\n\ndef go(c):\n    with c as clean:\n        clean(1)\n"),
    "javascript local": ("m.js", "function send() {}\nfunction go(client) {\n  const send = client.send;\n  send();\n}\n"),
    "javascript destructured": ("m.js", "function send() {}\nfunction go({ send }) {\n  send();\n}\n"),
    "typescript parameter": ("m.ts", "function send() {}\nexport function go(send: () => void) {\n  send();\n}\n"),
    "go parameter": ("m.go", "package m\n\nfunc send() {}\n\nfunc go_(send func()) {\n\tsend()\n}\n"),
    "go local": ("m.go", "package m\n\nfunc send() {}\n\nfunc go_(c Client) {\n\tsend := c.Send\n\tsend()\n}\n"),
    "rust parameter": ("m.rs", "fn send() {}\n\nfn go(send: fn()) {\n    send();\n}\n"),
    "php variable": ("m.php", "<?php\nfunction send() {}\nfunction go($send) {\n  $send();\n}\n"),
    "c parameter": ("m.c", "void send(void) {}\nvoid go(void (*send)(void)) {\n  send();\n}\n"),
    "kotlin parameter": ("m.kt", "fun send() {}\n\nfun go(send: () -> Unit) {\n    send()\n}\n"),
}


@pytest.mark.parametrize("case", HIDDEN)
def test_a_local_name_hides_the_function_with_the_same_name(case):
    path, src = HIDDEN[case]
    g = Graph({path: src})
    assert {s.name for s in g.files[path].symbols} >= {"clean" if "clean" in src else "send"}
    assert not {k: v for k, v in (g.to("go") | g.to("go_")).items() if v >= 0.9}


def test_the_function_itself_is_still_found_when_nothing_hides_it():
    for path, src in HIDDEN.values():
        name = "clean" if "clean" in src else "send"
        lead, end = ("<?php\n", ";") if path.endswith("php") else ("package m\n", "") if path.endswith("go") else ("", ";")
        bodies = {"py": f"def {name}(): pass\ndef go():\n    {name}()\n", "go": f"func {name}() {{}}\nfunc go_() {{\n\t{name}()\n}}\n", "rs": f"fn {name}() {{}}\nfn go() {{ {name}(); }}\n",
                  "kt": f"fun {name}() {{}}\nfun go() {{ {name}() }}\n", "c": f"void {name}(void) {{}}\nvoid go(void) {{ {name}(){end} }}\n"}
        g = Graph({path: lead + bodies.get(path[2:], f"function {name}() {{}}\nfunction go() {{ {name}(){end} }}\n")})
        assert [v >= 0.95 for v in (g.to("go") | g.to("go_")).values()] == [True], path


def test_rust_value_is_not_the_module_with_the_same_name():
    g = Graph({"Cargo.toml": "", "src/main.rs": "mod shape;\nuse shape::Square;\n\nfn go(shape: Other) {\n    shape.area();\n}\n\nfn path() {\n    shape::area();\n}\n", "src/shape.rs": "pub struct Square;\npub fn area() {}\n"})
    assert g.to("go") == {} and g.to("path") == {"src/shape.rs:area": 1.0}


def test_a_type_from_outside_is_not_ours():
    g = Graph({"src/models/User.php": "<?php\nnamespace App;\nuse Illuminate\\Auth\\User as Authenticatable;\nclass User extends Authenticatable {}\n",
               "a.py": "from requests import Session\n\ndef go():\n    s = Session()\n    s.transmit()\n", "b.py": "class Radio:\n    def transmit(self): pass\n"})
    assert not [e for e in g.linked.edges if e.kind == "inherits"] and g.to("go") == {}


# ---- overloads ---------------------------------------------------------------------------------
OVERLOADS = {
    "java": ("A.java", "class A {\n  void put(int a) {}\n  void put(int a, int b) {}\n  void put(String a, String b) {}\n  void one() { put(1); }\n  void two() { put(1, 2); }\n}\n"),
    "csharp": ("A.cs", "class A {\n  void put(int a) {}\n  void put(int a, int b) {}\n  void put(string a, string b) {}\n  void one() { put(1); }\n  void two() { put(1, 2); }\n}\n"),
    "kotlin": ("A.kt", "class A {\n  fun put(a: Int) {}\n  fun put(a: Int, b: Int) {}\n  fun put(a: String, b: String) {}\n  fun one() { put(1) }\n  fun two() { put(1, 2) }\n}\n"),
    "cpp": ("a.cpp", "class A {\n  void put(int a) {}\n  void put(int a, int b) {}\n  void put(char a, char b) {}\n  void one() { put(1); }\n  void two() { put(1, 2); }\n};\n"),
}


@pytest.mark.parametrize("lang", OVERLOADS)
def test_overloads_are_chosen_by_argument_count(lang):
    path, src = OVERLOADS[lang]
    g = Graph({path: src})
    calls = [(g.name(e.src_symbol), g.files[path].symbols[e.dst_symbol[1]].start_line, e.confidence, "argument type" in e.provenance) for e in g.linked.edges if e.kind == "calls"]
    assert sorted(calls) == [("A.one", 2, 1.0, False), ("A.two", 3, 0.95, True)], "two versions take two arguments, and only one of them takes numbers"


def test_optional_and_variable_arguments_count_towards_a_match():
    g = Graph({"A.cs": "class A {\n  void Log(string a, int level = 1) {}\n  void Log(string a, int b, params int[] rest) {}\n  void One() { Log(\"x\"); }\n  void Five() { Log(\"x\", 1, 2, 3, 4); }\n}\n"})
    lines = {g.name(e.src_symbol): (g.files["A.cs"].symbols[e.dst_symbol[1]].start_line, e.confidence) for e in g.linked.edges if e.kind == "calls"}
    assert lines == {"A.One": (2, 1.0), "A.Five": (3, 1.0)}


def test_typescript_overload_signatures_share_one_body():
    g = Graph({"a.ts": "class A {\n  put(a: number): void;\n  put(a: string, b: string): void;\n  put(a: any, b?: any) { }\n  go() { this.put(1); }\n}\n"})
    (edge,) = [e for e in g.linked.edges if e.kind == "calls"]
    assert g.files["a.ts"].symbols[edge.dst_symbol[1]].start_line == 4 and edge.confidence == 1.0


# ---- JavaScript functions stored on objects ----------------------------------------------------
def test_functions_assigned_to_properties_are_symbols():
    g = Graph({"lib/app.js": "var app = exports = module.exports = {};\napp.set = function set(k, v) { return this.lazy(k); };\napp.lazy = (k) => k;\n",
               "lib/view.js": "module.exports = View;\nfunction View(n) { this.lookup(n); }\nView.prototype.lookup = function lookup(n) { return n; };\n",
               "lib/util.js": "exports.compile = function (v) { return v; };\nexports.plain = plain;\nfunction plain() {}\n",
               "lib/ctrl.js": "module.exports = {\n  list(req) { return 1; },\n  show: (req) => 2,\n  helper,\n};\nfunction helper() {}\n",
               "index.js": "const app = require('./lib/app');\nconst View = require('./lib/view');\nconst { compile, plain } = require('./lib/util');\nconst ctrl = require('./lib/ctrl');\n"
                           "function go() {\n  app.set(1, 2);\n  new View('x');\n  compile(1);\n  plain();\n  ctrl.list();\n  ctrl.show();\n  ctrl.helper();\n}\n"})
    names = lambda p: {g.name((p, i)) for i, s in enumerate(g.files[p].symbols) if s.kind != "variable"}  # noqa: E731
    assert names("lib/app.js") == {"app.set", "app.lazy"} and names("lib/view.js") == {"View", "View.lookup"} and names("lib/ctrl.js") == {"default.list", "default.show", "helper"}
    assert g.to("app.set") == {"lib/app.js:app.lazy": 1.0} and g.to("View") == {"lib/view.js:View.lookup": 1.0}
    assert set(g.to("go")) == {"lib/app.js:app.set", "lib/view.js:View", "lib/util.js:compile", "lib/util.js:plain", "lib/ctrl.js:default.list", "lib/ctrl.js:default.show", "lib/ctrl.js:helper"}


# ---- re-exports --------------------------------------------------------------------------------
def test_names_are_followed_through_several_files():
    g = Graph({"src/deep/a.ts": "export function make() {}\nexport default function main() {}\n", "src/deep/index.ts": "export * from './a';\nexport { default as start } from './a';\n",
               "src/index.ts": "import { make } from './deep';\nexport { make as build };\nexport { start } from './deep';\n", "app.ts": "import { build, start as begin } from './src';\nfunction go() { build(); begin(); }\n",
               "pkg/__init__.py": "from .core import *\nfrom .core import inner as public\n", "pkg/core.py": "from .low import low\ndef inner(): pass\n", "pkg/low.py": "def low(): pass\n",
               "main.py": "from pkg import low, public\n\ndef run():\n    low()\n    public()\n"})
    assert g.to("go") == {"src/deep/a.ts:make": 1.0, "src/deep/a.ts:main": 1.0}
    assert g.to("run") == {"pkg/low.py:low": 1.0, "pkg/core.py:inner": 1.0}


# ---- calls decided while running ---------------------------------------------------------------
def test_function_tables_and_reflection_are_never_verified():
    g = Graph({"m.py": "def paid(e): pass\ndef lost(e): pass\nHANDLERS = {'paid': paid, 'lost': lost}\n\ndef any_one(k, e):\n    HANDLERS[k](e)\n\ndef one(e):\n    HANDLERS['paid'](e)\n\ndef unknown(k, e):\n    k.table[0](e)\n\n"
                       "class V:\n    def visit_a(self): pass\n    def visit_b(self): pass\n    def other(self): pass\n    def go(self, n):\n        getattr(self, 'visit_' + n)()\n    def named(self):\n        getattr(self, 'other')()\n"})
    assert g.to("any_one") == {"m.py:paid": 0.6, "m.py:lost": 0.6} and g.to("one") == {"m.py:paid": 0.85}
    assert g.to("V.go") == {"m.py:V.visit_a": 0.5, "m.py:V.visit_b": 0.5} and g.to("V.named") == {"m.py:V.other": 0.8}
    assert g.to("unknown") == {} and [u["line"] for u in g.linked.unresolved_calls] == [12]


def test_a_function_passed_in_is_called_by_the_receiver():
    g = Graph({"m.js": "function retry(action, n) { return action(); }\nfunction send() {}\nfunction go() { retry(send, 3); }\n"})
    assert g.to("retry") == {"m.js:send": 0.7}


# ---- types and inheritance ---------------------------------------------------------------------
TYPED = {
    "python": ("m.py", "class Repo:\n    def find_one(self): pass\n\nclass Other:\n    def find_one(self): pass\n\nclass Svc:\n    def __init__(self, repo: Repo):\n        self.store = repo\n    def go(self):\n        self.store.find_one()\n", 0.8),
    "typescript": ("m.ts", "class Repo { findOne() {} }\nclass Other { findOne() {} }\nclass Svc {\n  constructor(private readonly repo: Repo) {}\n  go() { this.repo.findOne(); }\n}\n", 0.95),
    "java": ("m.java", "class Repo { void findOne() {} }\nclass Other { void findOne() {} }\nclass Svc {\n  private final Repo repo;\n  Svc(Repo repo) { this.repo = repo; }\n  void go() { repo.findOne(); }\n}\n", 0.95),
    "csharp": ("m.cs", "class Repo { public void FindOne() {} }\nclass Other { public void FindOne() {} }\nclass Svc {\n  private readonly Repo _repo;\n  Svc(Repo repo) { _repo = repo; }\n  void go() { _repo.FindOne(); }\n}\n", 0.95),
    "go": ("m.go", "package m\n\ntype Repo struct{}\n\nfunc (r *Repo) FindOne() {}\n\ntype Other struct{}\n\nfunc (o *Other) FindOne() {}\n\ntype Svc struct {\n\trepo *Repo\n}\n\nfunc (s *Svc) run() {\n\ts.repo.FindOne()\n}\n", 0.95),
    "rust": ("m.rs", "struct Repo;\nimpl Repo { fn find_one(&self) {} }\nstruct Other;\nimpl Other { fn find_one(&self) {} }\nstruct Svc { repo: Repo }\nimpl Svc { fn go(&self) { self.repo.find_one(); } }\n", 0.95),
}


@pytest.mark.parametrize("lang", TYPED)
def test_the_declared_type_of_a_field_decides(lang):
    path, src, conf = TYPED[lang]
    g = Graph({path: src})
    got = g.to("Svc.go") | g.to("Svc.run")
    assert [k.split(":")[1].split(".")[0] for k in got] == ["Repo"] and set(got.values()) == {conf}


def test_what_a_function_returns_is_used():
    g = Graph({"m.py": "class Shape:\n    def area(self): pass\n\ndef make():\n    return Shape()\n\ndef go():\n    s = make()\n    s.area()\n    make().area()\n\ndef swapped(x):\n    s = Shape()\n    s = x\n    s.area()\n"})
    assert g.to("go")["m.py:Shape.area"] == 0.8
    assert g.to("swapped").get("m.py:Shape.area", 0) < 0.9, "the variable is set twice"


def test_an_interface_call_names_the_interface_and_the_possible_classes():
    one = "interface Store { void put(); }\nclass Disk implements Store { public void put() {} }\n"
    g = Graph({"A.java": one + "class U { void go(Store s) { s.put(); } }\n"})
    assert g.to("U.go") == {"A.java:Store.put": 0.95, "A.java:Disk.put": 0.8}
    g = Graph({"A.java": one + "class Net implements Store { public void put() {} }\nclass U { void go(Store s) { s.put(); } }\n"})
    assert g.to("U.go") == {"A.java:Store.put": 0.95, "A.java:Disk.put": 0.6, "A.java:Net.put": 0.6}
    assert g.to("Disk.put", "overrides") == {"A.java:Store.put": 0.95}


def test_super_and_overrides():
    g = Graph({"m.py": "class A:\n    def run(self): pass\n    def go(self):\n        self.run()\n\nclass B(A):\n    def run(self):\n        super().run()\n\nclass M: pass\n\nclass C(M, A):\n    def run(self):\n        super().run()\n"})
    assert g.to("B.run") == {"m.py:A.run": 0.95} and g.to("C.run") == {"m.py:A.run": 0.8}
    assert g.to("A.go") == {"m.py:A.run": 0.85, "m.py:B.run": 0.6, "m.py:C.run": 0.6}, "nobody can say which one runs"


def test_go_types_match_interfaces_by_their_methods():
    g = Graph({"m.go": "package m\n\ntype Shape interface {\n\tArea() int\n}\n\ntype Sq struct{}\n\nfunc (s Sq) Area() int { return 1 }\n\ntype No struct{}\n\nfunc (n No) Size() int { return 1 }\n"})
    assert g.to("Sq", "implements") == {"m.go:Shape": 0.8} and g.to("No", "implements") == {}


def test_type_mentions_are_not_calls():
    g = Graph({"m.ts": "interface Line { n: number }\nexport function go(lines: Line[]): Line { return lines[0]; }\n"})
    assert g.to("go") == {} and g.to("go", "references") == {"m.ts:Line": 1.0}


def test_recursion_is_shown_and_only_when_it_is_real():
    g = Graph({"m.py": "def fact(n):\n    return 1 if n < 2 else n * fact(n - 1)\n\ndef read(path):\n    return open(path).read()\n"})
    assert g.to("fact") == {"m.py:fact": 1.0} and g.to("read") == {}


# ---- hostile and heavy input -------------------------------------------------------------------
def seconds(work) -> float:
    best = 1e9
    for _ in range(2):
        t = time.perf_counter()
        work()
        best = min(best, time.perf_counter() - t)
    return best


GROWTH = {
    "sql text": ("python", lambda n: 'x = "' + "SELECT a " * n + '"\n', 1000),
    "short functions": ("javascript", lambda n: "function f(){}\n" * n, 1500),
    "short calls": ("python", lambda n: "f(1)\n" * n, 1500),
    "nested errors": ("python", lambda n: "x = " + "/*" * n + "\n", 1000),
    "blanks in a signature": ("python", lambda n: "def f(" + " " * n + "): pass\n", 4000),
    "one long name": ("python", lambda n: "def f(" + "_" * n + "): pass\n", 4000),
    "nested calls": ("python", lambda n: "f(" * n + ")" * n, 1000),
    "many comments": ("javascript", lambda n: "// a\n" * n + "function f(){}\n", 4000),
    "qualified functions": ("cpp", lambda n: "int A::f(){}\n" * n, 1500),
    "calls on one line": ("javascript", lambda n: "a.b(c);" * n, 1000),
    "script tag": ("html", lambda n: "<script " + "a " * n, 4000),
}


@pytest.mark.parametrize("case", GROWTH)
def test_work_grows_with_the_size_of_the_file(case):
    """Sizes differ by 8: linear work takes about 8 times as long, quadratic work 64 times."""
    lang, make, n = GROWTH[case]
    for run in (lambda s: parse_source(lang, s), lambda s: explain_selection(lang, s, 1, 40)):
        small, large = make(n).encode(), make(n * 8).encode()
        a, b = seconds(lambda s=small, run=run: run(s)), seconds(lambda s=large, run=run: run(s))
        assert b < 0.4 or b / a < 28, f"{len(small)} bytes took {a:.3f} s, {len(large)} bytes took {b:.3f} s"


def test_an_ordinary_file_is_parsed_quickly():
    """Reading node text must not copy the file each time. Compared with the bare grammar, so a slow machine does not matter."""
    from codescope.intel.parsing import parse_bytes

    body = "".join(f"// Handle{i} answers.\nfunc (s *Server) Handle{i}(w Writer, r *Request) error {{\n\tuser, err := s.users.Find(r.ID)\n\tif err != nil {{\n\t\treturn err\n\t}}\n\treturn w.Write(user.Name)\n}}\n\n" for i in range(600))
    src = ("package web\n\n" + body).encode()
    assert 95_000 < len(src) < 130_000
    bare, full = seconds(lambda: parse_bytes("go", src)), seconds(lambda: parse_source("go", src))
    assert full < max(60 * bare, 2.5), f"tree {bare:.3f} s, analysis {full:.3f} s"


def test_threads_can_explain_and_parse_at_the_same_time():
    src = ("def f(a):\n    for x in a:\n        print(x)\n\n" * 300).encode()
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda i: explain_selection("python", src, 1, 3)["title"] if i % 2 else len(parse_source("python", src).symbols), range(40)))
    assert set(got) == {"Function f", 300}


@pytest.mark.parametrize("lang,src", [("python", "f(" * 5000 + ")" * 5000), ("javascript", "if(a){" * 3000 + "}" * 3000), ("python", "\n".join(" " * i + "for a in b:" for i in range(400)) + "\n" + " " * 400 + "x = 1\n"),
                                      ("rust", "use " + "a::{" * 3000 + "b" + "}" * 3000 + ";"), ("javascript", "x = " + "(" * 3000 + "1" + ")" * 3000), ("json", "[" * 5000 + "]" * 5000)])
def test_deep_nesting_is_answered_with_a_stated_limit(lang, src):
    pf = parse_source(lang, src.encode())
    assert pf.parsed and not pf.note.startswith("Parser failed")
    link({"a": pf})
    for level in ("beginner", "deep"):
        ex = explain_selection(lang, src.encode(), 1, src.count("\n") + 1, level)
        assert ex["simple"] and (ex["limits"] or lang in ("rust", "json"))


def test_a_long_chain_of_classes_is_survivable():
    src = "class C0: pass\n" + "".join(f"class C{i}(C{i - 1}): pass\n" for i in range(1, 3000)) + "\ndef go(x: C2999):\n    x.missing_method()\n"
    assert Graph({"m.py": src}).to("go") == {}


# ---- found on real repositories ----------------------------------------------------------------
def test_loading_on_demand_binds_the_part_that_is_used():
    g = Graph({"editor.ts": "export function mount() {}\nexport default function Editor() {}\n", "page.tsx": "export function Page() { return <p/>; }\n",
               "main.tsx": "import { lazy } from 'react';\nconst Ed = lazy(() => import('./editor'));\nconst Pg = lazy(() => import('./page').then(m => ({ default: m.Page })));\n"
                           "export async function open() {\n  const editor = await import('./editor');\n  editor.mount();\n}\nexport function App() { return <div><Ed/><Pg/></div>; }\n",
               "late.js": "const helper = require('./tool').helper;\nfunction go() { helper(); require('./' + name); }\n", "tool.js": "exports.helper = function () {};\n",
               "plug.py": "import importlib\nmod = importlib.import_module('extra')\n\ndef go2():\n    mod.start()\n", "extra.py": "def start(): pass\n"})
    assert g.to("open") == {"editor.ts:mount": 1.0} and g.to("App", "renders") == {"editor.ts:Editor": 1.0, "page.tsx:Page": 1.0}
    assert g.to("go") == {"tool.js:helper": 1.0} and g.to("go2") == {"extra.py:start": 0.85} and set(g.imports("late.js")) == {"tool.js"}


def test_two_names_for_one_function_and_calls_through_exports():
    g = Graph({"r.js": "var res = module.exports = {};\nres.contentType = res.type = function contentType(t) {};\nres.send = function () { this.type('x'); this.contentType('y'); };\n",
               "u.js": "exports.one = function () {};\nexports.all = function (xs) { exports.one(); return xs.map(exports.one); };\nfunction log() {}\nfunction go() { log.call(null); }\nfunction later() { return log.bind(null); }\n"})
    assert g.to("res.send") == {"r.js:res.contentType": 1.0}
    assert g.to("all") == {"u.js:one": 1.0} and g.to("go") == {"u.js:log": 1.0} and g.to("later") == {"u.js:log": 0.8}


def test_a_field_is_not_the_local_variable_with_its_name():
    g = Graph({"p/__init__.py": "from . import cli\n", "p/cli.py": "class Group:\n    def add_one(self): pass\n",
               "p/app.py": "from . import cli\n\nclass App:\n    def __init__(self):\n        self.cli = cli.Group()\n    def go(self):\n        self.cli.add_one()\n", "use.py": "import p\n\ndef run():\n    p.cli.Group()\n"})
    assert g.to("App.__init__") == {"p/cli.py:Group": 1.0} and g.to("App.go") == {"p/cli.py:Group.add_one": 0.95} and g.to("run") == {"p/cli.py:Group": 1.0}


def test_generic_base_classes_and_decorators():
    g = Graph({"m.py": "class Mixin[T]: pass\n\nclass A(Mixin[int]): pass\n\ndef twice(f):\n    return f\n\n@twice\ndef go(): pass\n"})
    assert g.to("A", "inherits") == {"m.py:Mixin": 1.0}
    assert g.to("", "calls") == {} and g.to("go", "references") == {"m.py:twice": 1.0}, "one place, one relationship"
    many = Graph({"m.py": "def tag(n):\n    return n\n\nclass App:\n    def route(self, p):\n        return p\n\napp = App()\n\n@tag('x')\ndef a(): pass\n\n@app.route('/')\ndef b(): pass\n"})
    assert [e for e in many.linked.edges if e.kind == "calls" and e.line > 8] == [] and many.to("a", "references") == {"m.py:tag": 1.0} and set(many.to("b", "references")) == {"m.py:App.route"}


def test_product_code_is_not_said_to_call_tests_and_examples():
    g = Graph({"src/a.js": "function go(x) { x.transmogrify(); }\n", "examples/b.js": "class B { transmogrify() {} }\n", "src/c.js": "class C { run() { this.step(); } step() {} }\nmodule.exports = C;\n",
               "test/d.js": "const C = require('../src/c');\nclass D extends C { step() {} }\n"})
    assert g.to("go") == {} and g.to("C.run") == {"src/c.js:C.step": 1.0}


def test_go_function_literals_and_small_types():
    g = Graph({"m.go": "package m\n\ntype Ctx struct{}\n\nfunc (c *Ctx) Header() {}\n\ntype errs []int\n\nfunc (e errs) Last() {}\n\nfunc (e errs) All() {\n\te.Last()\n}\n\nfunc Auth() func(c *Ctx) {\n\treturn func(c *Ctx) {\n\t\tc.Header()\n\t}\n}\n"})
    assert g.to("errs.All") == {"m.go:errs.Last": 0.95} and g.to("Auth") == {"m.go:Ctx.Header": 0.95}


def test_calls_inside_rust_macros_and_java_method_references():
    g = Graph({"m.rs": "struct Sq;\nimpl Sq { fn area(&self) -> i32 { 1 } }\nfn helper(a: i32) {}\nfn go(s: Sq) {\n    println!(\"{} {}\", s.area(), helper(2));\n}\n",
               "A.java": "class Named { String getName() { return null; } }\nclass A { void go() { sorted(Named::getName); } }\n"})
    assert g.to("go") == {"m.rs:Sq.area": 0.95, "m.rs:helper": 1.0} and g.to("A.go") == {"A.java:Named.getName": 0.8}


def test_importing_a_submodule_binds_its_package():
    g = Graph({"p/__init__.py": "from .core import make\n", "p/core.py": "def make(): pass\n", "p/views.py": "def show(): pass\n", "t.py": "import p.views\n\ndef go():\n    p.make()\n    p.views.show()\n"})
    assert g.to("go") == {"p/core.py:make": 1.0, "p/views.py:show": 0.85}


def test_a_second_python_definition_replaces_the_first():
    g = Graph({"m.py": "def f(): pass\n\ndef f(): pass\n\nclass A:\n    def g(self): pass\n    def g(self): pass\n    def go(self):\n        f()\n        self.g()\n"})
    assert {(g.name(e.dst_symbol), g.files["m.py"].symbols[e.dst_symbol[1]].start_line, e.confidence >= 0.95) for e in g.linked.edges if e.kind == "calls"} == {("f", 3, True), ("A.g", 7, True)}
    either = Graph({"m.py": "if X:\n    def f(): pass\nelse:\n    def f(): pass\n\ndef go():\n    f()\n"})
    assert all(c < 0.95 for c in either.to("go").values()) and either.to("go")


def test_overload_stubs_are_never_called():
    src = "from typing import overload\nimport typing as t\n\n@overload\ndef f(a: int) -> int: ...\n@t.overload\ndef f(a: str) -> str: ...\ndef f(a):\n    return a\n\nclass A:\n    @overload\n    def g(self, a: int): ...\n    def g(self, a): pass\n    def go(self):\n        f(1)\n        self.g(1)\n"
    for files, caller in (({"m.py": src}, "A.go"), ({"m.py": src, "n.py": "from m import f\n\ndef go():\n    f(2)\n"}, "go")):
        g = Graph(files)
        lines = {g.files["m.py"].symbols[e.dst_symbol[1]].start_line for e in g.linked.edges if e.kind == "calls" and g.name(e.src_symbol) == caller and e.confidence >= 0.95}
        assert lines == ({8, 14} if caller == "A.go" else {8})


def test_variables_of_a_comprehension_hide_outer_names():
    g = Graph({"m.py": "def item(): pass\n\ndef other(): pass\n\ndef go(fs):\n    return [item() for item in fs] + [other() for x in fs]\n"})
    assert g.to("go") == {"m.py:other": 1.0}


def test_only_a_parameter_that_is_itself_called_receives_a_function():
    g = Graph({"m.py": "def main(): pass\n\ndef run(cli, then):\n    cli.main()\n    then()\n\ndef go():\n    run(main, main)\n    run2(main)\n\ndef run2(cli):\n    cli.invoke2()\n"})
    assert g.to("run") == {"m.py:main": 0.7} and g.to("run2") == {}


def test_rust_crates_that_pass_others_on():
    toml = '[package]\nname = "{}"\n'
    g = Graph({"crates/grep/src/lib.rs": "pub extern crate grep_cli as cli;\npub use grep_printer as printer;\n", "crates/cli/src/lib.rs": "pub fn stdout() {}\npub struct Reader;\nimpl Reader { pub fn new() {} }\n", "crates/printer/src/lib.rs": "pub fn paint() {}\n",
               "crates/core/src/main.rs": "use grep::cli::Reader;\nuse grep::printer;\n\nfn main() {\n    grep::cli::stdout();\n    Reader::new();\n    printer::paint();\n}\n"} |
              {f"crates/{d}/Cargo.toml": toml.format(n) for d, n in (("grep", "grep"), ("cli", "grep-cli"), ("printer", "grep-printer"), ("core", "core"))})
    assert g.to("main") == {"crates/cli/src/lib.rs:stdout": 1.0, "crates/cli/src/lib.rs:Reader.new": 1.0, "crates/printer/src/lib.rs:paint": 1.0}


def test_rust_full_paths_macros_and_chains_with_nested_arguments():
    g = Graph({"src/main.rs": "mod messages;\nmod w;\nuse crate::w::Args;\nfn a(e: i32) {\n    crate::messages::err(e);\n    crate::w::Args::one();\n}\nfn b(e: i32) {\n    msg!(\"{}\", crate::messages::err(e));\n}\nfn c(args: &Args) {\n    let mut s = args.worker(\n        args.two(1, args.three(4)),\n    )?;\n    s.search(1);\n}\n",
               "src/messages.rs": "pub fn err(e: i32) {}\n", "src/w.rs": "pub struct Args;\npub struct Worker<W> { w: W }\nimpl Args {\n    pub(crate) fn worker<W: X>(&self, a: A) -> anyhow::Result<Worker<W>> { x() }\n    fn one() {}\n    fn two(&self) {}\n    fn three(&self) {}\n}\nimpl<W: X> Worker<W> {\n    pub(crate) fn search(&mut self) {}\n}\n"})
    assert g.to("a") == {"src/messages.rs:err": 1.0, "src/w.rs:Args.one": 1.0} and g.to("b") == {"src/messages.rs:err": 1.0}
    assert g.to("c")["src/w.rs:Worker.search"] == 0.95


# ---- guesses that cannot be right --------------------------------------------------------------
SHAPES = "class Base:\n    def show(self):\n        self.text()\n    def text(self): pass\n\nclass Left(Base):\n    def run(self):\n        self.text()\n    def text(self): pass\n\nclass Right(Base):\n    def text(self): pass\n\nclass Own(Base):\n    def show(self): pass\n    def text(self): pass\n\nclass Up(Base):\n    def show(self):\n        super().show()\n    def text(self): pass\n\n"


def test_replacements_that_cannot_run_are_left_out():
    g = Graph({"m.py": SHAPES + "def made():\n    b = Base()\n    b.text()\n\ndef given(b: Base):\n    b.text()\n\ndef left(x: Left):\n    x.text()\n"})
    assert g.to("made") == {"m.py:Base": 1.0, "m.py:Base.text": 0.95}, "the object was created as Base"
    assert set(g.to("given")) == {f"m.py:{k}.text" for k in ("Base", "Left", "Right", "Own", "Up")}
    assert set(g.to("left")) == {"m.py:Left.text"} and set(g.to("Left.run")) == {"m.py:Left.text"}, "Right is not a kind of Left"
    assert set(g.to("Base.show")) == {f"m.py:{k}.text" for k in ("Base", "Left", "Right", "Up")}, "Own has a show() of its own; Up passes the call on"


def test_an_object_seen_through_an_interface_keeps_its_implementation():
    g = Graph({"m.go": "package m\n\ntype Writer interface {\n\tFlush()\n}\n\ntype file struct{}\n\nfunc (f *file) Flush() {}\n\nfunc Go(f *file) {\n\tw := Writer(f)\n\tw.Flush()\n}\n"})
    assert g.to("Go")["m.go:file.Flush"] == 0.8


def test_default_bodies_and_forwarding_implementations_of_traits():
    src = "pub trait Match {\n    fn at(&self) -> i32;\n    fn find(&self) -> i32 { self.at() }\n    fn both(&self) -> i32 { self.find() }\n}\npub struct R;\nimpl Match for R {\n    fn at(&self) -> i32 { 1 }\n}\n%simpl<'a, M: Match> Match for &'a M {\n    fn at(&self) -> i32 { (*self).at() }\n    fn find(&self) -> i32 { (*self).find() }\n}\n"
    other = "pub struct T;\nimpl Match for T {\n    fn at(&self) -> i32 { 3 }\n    fn find(&self) -> i32 { 4 }\n}\n"

    def calls(text: str) -> dict:
        g = Graph({"m.rs": text})
        line = lambda ref: g.files["m.rs"].symbols[ref[1]].start_line  # noqa: E731
        return {(line(e.src_symbol), line(e.dst_symbol)): (e.confidence, e.provenance.split(",")[0]) for e in g.linked.edges if e.kind == "calls" and line(e.src_symbol) < 6}

    one, two = calls(src % ""), calls(src % other)
    assert set(one) == {(3, 2), (3, 8), (4, 3)} and one[(3, 8)] == (0.8, "only implementation in this repository"), "the implementation for &M only hands the call on"
    assert set(two) == {(3, 2), (3, 8), (4, 3), (4, 13)} and two[(3, 8)] == two[(4, 13)] == (0.6, "may run instead"), "T never runs the default find()"


BY_TYPE = {
    "java": ("A.java", "class Pet {\n  String getName() { return n; }\n}\nclass A {\n  void f(String a) {}\n  void f(Integer a) {}\n  void lit() { f(\"x\"); }\n  void num(int id) { f(id); }\n  void ret(Pet p) { f(p.getName()); }\n  void unknown() { f(b.c); }\n}\n"),
    "csharp": ("A.cs", "class Pet {\n  string GetName() { return n; }\n}\nclass A {\n  void F(string a) {}\n  void F(int a) {}\n  void lit() { F(\"x\"); }\n  void num(int id) { F(id); }\n  void ret(Pet p) { F(p.GetName()); }\n  void unknown() { F(b.c); }\n}\n"),
    "kotlin": ("A.kt", "class Pet {\n  fun getName(): String { return n }\n}\nclass A {\n  fun f(a: String) {}\n  fun f(a: Int) {}\n  fun lit() { f(\"x\") }\n  fun num(id: Int) { f(id) }\n  fun ret(p: Pet) { f(p.getName()) }\n  fun unknown() { f(b.c) }\n}\n"),
}


@pytest.mark.parametrize("lang", BY_TYPE)
def test_overloads_are_chosen_by_argument_type(lang):
    path, src = BY_TYPE[lang]
    g = Graph({path: src})
    got: dict[str, list] = {}
    for e in g.linked.edges:
        line = g.files[path].symbols[e.dst_symbol[1]].start_line if e.kind == "calls" else 0
        if line in (5, 6):
            got.setdefault(g.name(e.src_symbol), []).append((line, e.confidence, e.provenance))
    assert [x[:2] for x in got["A.lit"]] == [(5, 0.95)] and [x[:2] for x in got["A.num"]] == [(6, 0.95)] and [x[:2] for x in got["A.ret"]] == [(5, 0.95)]
    assert sorted(got["A.unknown"]) == [(5, 0.5, "one of 2 versions"), (6, 0.5, "one of 2 versions")]


def test_a_method_called_on_a_parameter_does_not_call_the_parameter():
    g = Graph({"m.py": "class Ctx:\n    def forward(__self, cmd):\n        return __self.invoke(cmd)\n\ndef later(cmd):\n    return cmd()\n\ndef job(): pass\n\ndef go():\n    Ctx.forward(job, job)\n    later(job)\n"})
    assert g.to("Ctx.forward") == {} and g.to("later") == {"m.py:job": 0.7}


def test_imports_inside_a_function_belong_to_it():
    g = Graph({"src/main.rs": "mod w;\nfn a() {\n    use crate::w::One as Sep;\n    Sep::new();\n}\nfn b() {\n    use crate::w::Two as Sep;\n    Sep::new();\n}\n", "src/w.rs": "pub struct One;\nimpl One { pub fn new() {} }\npub struct Two;\nimpl Two { pub fn new() {} }\n",
               "m.py": "def a2():\n    from x import run\n    run()\n\ndef b2():\n    from y import run\n    run()\n", "x.py": "def run(): pass\n", "y.py": "def run(): pass\n"})
    assert g.to("a") == {"src/w.rs:One.new": 1.0} and g.to("b") == {"src/w.rs:Two.new": 1.0}
    assert g.to("a2") == {"x.py:run": 1.0} and g.to("b2") == {"y.py:run": 1.0}


def test_a_parameter_hides_the_function_with_its_name():
    g = Graph({"m.py": "def line(): pass\n\ndef paint(line):\n    draw(line)\n\ndef draw(x): pass\n"})
    assert g.to("paint") == {"m.py:draw": 1.0}


def test_a_module_loaded_by_name_inside_a_function_stays_inferred():
    g = Graph({"m.py": "import importlib\n\ndef go():\n    mod = importlib.import_module('plug')\n    mod.run()\n", "plug.py": "def run(): pass\n"})
    assert g.to("go") == {"plug.py:run": 0.85}


# ---- documentation ------------------------------------------------------------------------------
def test_a_block_comment_belongs_to_the_function_below_one_blank_line():
    src = ("/**\n * Shop library, version two.\n */\n\nfunction first() {}\n\n/**\n * Module dependencies.\n */\n\nfunction second() {}\n\n/**\n * Takes the money.\n */\n\napp.pay = function pay() {};\n\n"
           "/**\n * Too far away.\n */\n\n\nfunction third() {}\n\n/** @typedef {Object} Order the order */\n\nfunction fourth() {}\n\n// a remark on something else\n\nfunction fifth() {}\n\n/**\n * Sends the mail.\n */\n\nexports.mail = exports.post = function () {};\n")
    docs = {s.name: s.doc for s in parse_source("javascript", src.encode()).symbols}
    assert docs["pay"] == "Takes the money." and "Sends the mail." in docs.values()
    assert [docs[n] for n in ("first", "second", "third", "fourth", "fifth")] == [""] * 5
    java = "package a;\n/** What the class is. */\nclass A {\n  int x;\n\n  /** Adds two numbers. */\n\n  int add(int a, int b) { return a + b; }\n}\n"
    assert next(s.doc for s in parse_source("java", java.encode()).symbols if s.name == "add") == "Adds two numbers."


def test_a_call_on_another_object_does_not_reach_the_function_it_stands_in():
    g = Graph({"app.js": "var app = {};\napp.dispatch_all = function dispatch_all(path) {\n  return this.router.dispatch_all(path);\n};\n"})
    assert not [e for e in g.linked.edges if e.kind == "calls" and e.src_symbol == e.dst_symbol]

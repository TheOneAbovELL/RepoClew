"""Explanations of specific constructs, in the sample repository."""

from __future__ import annotations

import re

import pytest
from conftest import SAMPLE

from repoclew.intel import naming
from repoclew.intel.explain import LEVELS, explain_selection

PRICING = (SAMPLE / "backend/app/services/pricing.py").read_bytes()


def at(src: bytes, needle: str) -> int:
    return next(i for i, ln in enumerate(src.decode().splitlines(), 1) if needle in ln)


def test_simple_loop_for_a_beginner():
    n = at(PRICING, "for price in prices")
    ex = explain_selection("python", PRICING, n, n + 1, "beginner")
    assert "taking them one by one" in ex["simple"] and "`total` holds the overall total" in ex["simple"]
    assert "after the third it is 18" in ex["example"]
    assert "iterat" not in ex["simple"].lower() and "accumulator" not in ex["simple"].lower()
    assert [r["start"] for r in ex["lines"]] == [n, n + 1]
    assert any("empty" in e["text"] for e in ex["edge_cases"])


def test_levels_differ_for_the_same_selection():
    n = at(PRICING, "for price in prices")
    texts = {lv: explain_selection("python", PRICING, n, n + 1, lv) for lv in LEVELS}
    assert texts["beginner"]["simple"] != texts["advanced"]["simple"]
    assert "iterator" in texts["advanced"]["lines"][0]["text"] and "O(n)" in texts["advanced"]["complexity"]
    assert texts["beginner"]["complexity"] == ""


def test_condition():
    n = at(PRICING, "if quantity >= 10")
    ex = explain_selection("python", PRICING, n, n + 5, "beginner")
    text = " ".join(r["text"] for r in ex["lines"])
    assert "`quantity` is at least `10`" in text and "hand back `0.15`" in text and "none of the checks above were true" in text


def test_single_line_inside_a_block():
    n = at(PRICING, "total += price")
    ex = explain_selection("python", PRICING, n, n)
    assert ex["simple"] == "Add `price` to `total`, and remember the new amount in `total`."


def test_function_uses_its_documentation():
    s = at(PRICING, "def order_total")
    ex = explain_selection("python", PRICING, s, s + 11)
    assert ex["title"] == "Function order_total" and ex["simple"].startswith("Calculate the full price of an order in cents")
    assert ex["inputs"][0]["name"] == "lines"


def test_unknown_purpose_is_admitted():
    ex = explain_selection("python", b"def zq(a):\n    return a\n", 1, 2)
    assert "does not say why" in ex["purpose"]


def test_class():
    src = (SAMPLE / "backend/app/models.py").read_bytes()
    s = at(src, "class Order(Base)")
    ex = explain_selection("python", src, s, at(src, "class OrderItem") - 3)
    assert ex["title"] == "Class Order" and "builds on `Base`" in ex["simple"] and "customer_id" in {i["name"] for i in ex["inputs"]}


def test_react_state_and_network_call():
    app = (SAMPLE / "web/src/App.tsx").read_bytes()
    n = at(app, "useState<CartLine[]>")
    assert "Calling `setLines` changes it and redraws the screen" in explain_selection("tsx", app, n, n)["simple"]
    api = (SAMPLE / "web/src/api.ts").read_bytes()
    s = at(api, "export async function signIn")
    ex = explain_selection("typescript", api, s, s + 11)
    assert any("network request" in x for x in ex["effects"]) and any("network can fail" in x["text"] for x in ex["edge_cases"])
    assert {"name": "Can raise", "text": "`Error`"} in ex["outputs"]


@pytest.mark.parametrize("start,end", [(1, 1), (5, 5), (36, 36), (1, 36), (9999, 10000), (20, 3)])
def test_any_range_is_answered(start, end):
    ex = explain_selection("python", PRICING, start, end)
    assert ex["simple"] and 1 <= ex["start"] <= ex["end"] <= 36


def test_file_without_grammar_says_so():
    ex = explain_selection("text", b"hello\nworld\n", 1, 2)
    assert ex["limits"] and "no syntax parser" in ex["limits"][0]


# ---- running totals ----------------------------------------------------------------------------
LOOPS = {
    "own total": ("total", [("python", "for x in xs:\n    total += x.price\n"), ("javascript", "for (const x of xs) {\n  total += x.price;\n}\n"), ("java", "class A { void f() {\nfor (Item x : xs) {\n  total += x.price;\n}\n} }\n"),
                             ("go", "package a\nfunc f() {\nfor _, x := range xs {\n\ttotal += x.Price\n}\n}\n"), ("python", "for x in xs:\n    self.total = self.total + x\n"), ("rust", "fn f() {\nfor x in xs {\n    total += x;\n}\n}\n")]),
    "count": ("count", [("python", "for x in xs:\n    n += 1\n"), ("csharp", "class A { void F() {\nforeach (var x in xs) {\n  n += 1;\n}\n} }\n")]),
    "another object each time": ("", [("python", "for line in lines:\n    book = books[line.id]\n    book.stock -= line.quantity\n"), ("python", "for book in books:\n    book.stock += 1\n"), ("javascript", "for (const line of lines) {\n  const book = find(line);\n  book.stock -= line.quantity;\n}\n"),
                                      ("java", "class A { void f() {\nfor (Line l : lines) {\n  Book book = find(l);\n  book.stock -= l.quantity;\n}\n} }\n"), ("go", "package a\nfunc f() {\nfor _, l := range lines {\n\tb := find(l)\n\tb.Stock -= l.Quantity\n}\n}\n"),
                                      ("php", "<?php\nforeach ($lines as $line) {\n  $book = find($line);\n  $book->stock -= $line->quantity;\n}\n"), ("rust", "fn f() {\nfor l in lines {\n    let b = find(l);\n    b.stock -= l.quantity;\n}\n}\n"),
                                      ("csharp", "class A { void F() {\nforeach (var b in books) {\n  b.Stock += 1;\n}\n} }\n"), ("javascript", "for (const row of rows) {\n  let sum = 0;\n  sum += row.a;\n}\n")]),
    "one amount per key": ("tally", [("python", "for w in words:\n    counts[w] += 1\n"), ("javascript", "for (const w of words) {\n  counts[w] += 1;\n}\n"), ("java", "class A { void f() {\nfor (int i = 0; i < n; i++) {\n  sums[i] += 2;\n}\n} }\n"),
                                     ("go", "package a\nfunc f() {\nfor _, w := range words {\n\tcounts[w] += 1\n}\n}\n"), ("ruby", "for w in words\n  counts[w] += 1\nend\n"), ("python", "for w in words:\n    key = w.lower()\n    counts[key] += 1\n")]),
    "counting down": ("remainder", [("python", "for x in xs:\n    budget -= x.cost\n"), ("javascript", "for (const x of xs) {\n  this.budget -= x.cost;\n}\n"), ("go", "package a\nfunc f() {\nfor _, x := range xs {\n\tbudget -= x.Cost\n}\n}\n")]),
}
SAID = {"total": "holds the overall total", "count": "how many times", "tally": "separate amount for each", "remainder": "what is left"}


@pytest.mark.parametrize("kind,lang,src", [(k, lang, src) for k, cases in LOOPS.values() for lang, src in cases])
def test_only_what_survives_a_pass_is_a_running_total(kind, lang, src):
    a = next(i for i, ln in enumerate(src.splitlines(), 1) if ln.startswith("for"))
    b = next((i for i, ln in enumerate(src.splitlines(), 1) if i > a and ln in ("}", "end")), len(src.splitlines()))
    ex = explain_selection(lang, src.encode(), a, b)
    assert ex["title"] == "Loop"
    assert {k for k, said in SAID.items() if said in ex["simple"]} == ({kind} if kind else set()), ex["simple"]
    assert ("accumulator" in {c["id"] for c in ex["concepts"]}) == (kind in ("total", "count"))
    assert ("combine every item into one value" in ex["purpose"]) == (kind in ("total", "count"))


def test_reserving_stock_is_not_a_total():
    src = (SAMPLE / "backend/app/services/checkout.py").read_bytes()
    for level in LEVELS:
        ex = explain_selection("python", src, 15, 20, level)
        assert "total" not in ex["simple"] + ex["purpose"] and "one value" not in ex["purpose"] and "Running total" not in {c["name"] for c in ex["concepts"]}


# ---- wording -----------------------------------------------------------------------------------
def whole(lang: str, src: str, level: str = "beginner") -> dict:
    return explain_selection(lang, src.encode(), 1, len(src.splitlines()), level)


def said(ex: dict) -> str:
    return " ".join([ex["simple"], ex["purpose"], *(r["text"] for r in ex["lines"]), *(e["text"] for e in ex["edge_cases"]), *(c["text"] for c in ex["concepts"]), *(o["text"] for o in ex["outputs"])])


NOT_RECURSIVE = [("python", "def read(path):\n    return open(path).read()\n"), ("python", "class A:\n    def save(self):\n        super().save()\n        save()\n"), ("javascript", "function get(x) {\n  return cache.get(x);\n}\n"),
                 ("java", "class A {\n  int area(int a) {\n    return area(a, 1);\n  }\n}\n"), ("go", "package a\nfunc Close() {\n\tf.Close()\n}\n")]
RECURSIVE = [("python", "def f(n):\n    return f(n - 1)\n"), ("python", "class A:\n    def f(self, n):\n        return self.f(n - 1)\n"), ("java", "class A {\n  int f(int n) {\n    return f(n - 1);\n  }\n}\n"), ("javascript", "const f = (n) => {\n  return f(n - 1);\n};\n")]


@pytest.mark.parametrize("lang,src,expected", [(*x, False) for x in NOT_RECURSIVE] + [(*x, True) for x in RECURSIVE])
def test_only_a_real_self_call_is_recursion(lang, src, expected):
    start = 2 if src.startswith(("class", "package")) else 1
    ex = explain_selection(lang, src.encode(), start, len(src.splitlines()) - (lang == "java"))
    assert any("calls itself" in x for x in ex["execution"]) == expected == ("recursion" in {c["id"] for c in ex["concepts"]})


def test_the_final_answer_comes_first_and_early_ones_are_separate():
    src = "package a\nfunc Load(p string) (*User, error) {\n\tif p == \"\" {\n\t\treturn nil, errEmpty\n\t}\n\tu, err := read(p)\n\tif err != nil {\n\t\treturn nil, err\n\t}\n\treturn u, nil\n}\n"
    ex = explain_selection("go", src.encode(), 2, 11)
    assert ex["outputs"][0] == {"name": "Returns", "text": "`u`, and no error"}
    assert [o["name"] for o in ex["outputs"]] == ["Returns", "Returns early", "Returns early"] and "something went wrong" in ex["outputs"][2]["text"]
    inner = whole("python", "def outer(xs):\n    def inner(x):\n        return x + 1\n    return map(inner, xs)\n")
    assert [o["text"] for o in inner["outputs"]] == ["each item of `xs` changed by `inner`"], "a return of a function inside is not an answer of this one"


@pytest.mark.parametrize("name,reads", [("prepare_order", "prepares order"), ("dispatchEvent", "dispatches event"), ("is_valid", "checks whether it is valid"), ("wrapHandler", ""), ("request_context", ""), ("notify_users", "notifies users"), ("setUpClass", "sets up class"), ("zq", "")])
def test_a_reading_of_a_name_is_marked_as_one(name, reads):
    ex = whole("python", f"def {name}(a):\n    return b(a)\n")
    if reads:
        assert f"Going by its name, this function {reads}" in ex["simple"] and "read from its name" in ex["purpose"]
    else:
        assert "read from its steps" in ex["simple"] and "does not say why" in ex["purpose"]


def test_short_selection_tells_everything_and_long_one_is_grouped():
    short = whole("python", '"""Notes."""\n# hello\na = load()\nb = a + 1\nprint(b)\n')
    assert "First, " in short["simple"] and "then, " in short["simple"].lower() and "Finally, show `b` on the screen" in short["simple"] and "written for people" not in short["simple"]
    long = whole("python", "import a\nimport b\n" + "".join(f"x{i} = {i}\n" for i in range(6)) + "def f(): pass\ndef g(): pass\nf()\n")
    assert "Lines 1 to 2: bring in code from 2 other places" in long["simple"] and "prepare 6 values" in long["simple"] and "define 2 functions: `f` and `g`" in long["simple"]


CONSTRUCTS = [
    ("python", "b = a[1:3]\n", "slice", "from position `1` up to, but not including, `3`"), ("python", "b = a[-1]\n", None, "the last entry of `a`"), ("python", "b = [x * 2 for x in a if x > 1]\n", "comprehension", "going through `a`"),
    ("python", "b = 1 if ok else 2\n", "ternary", "otherwise `2`"), ("javascript", "const { a, b } = f();\n", "destructuring", "split it into `a` and `b`"), ("typescript", "const n = user?.address?.city;\n", "optional_chaining", "or nothing if a part before `?.` is missing"),
    ("javascript", "const p = port ?? 3000;\n", "fallback", "or `3000` if that is missing"), ("python", "def f():\n    yield 1\n", "generator", "Hand out `1`, pause"), ("python", "with open(p) as f:\n    f.read()\n", "context", "close it automatically"),
    ("python", "t = f'{name}: {n:.2f}'\n", "text", "with `name` and `n` filled in"), ("java", "class A {\n  String t() {\n    return \"/a/{id}\";\n  }\n}\n", None, 'the text `"/a/{id}"`.'), ("go", "package a\nfunc f() {\n\tgo work()\n}\n", "goroutine", "without waiting for it"),
    ("go", "package a\nfunc f() {\n\tp := &x\n}\n", "pointer", "the place in memory of `x`"), ("rust", "fn f(a: &str) -> Result<i32, E> {\n    let n = parse(a)?;\n    Ok(n)\n}\n", "propagate", "stopping here if it failed"), ("rust", "fn f(a: &str) {}\n", "ownership", "lends the value"),
    ("typescript", "const xs: Array<number> = [];\n", "generic", "fills in a blank"), ("javascript", "const ok = /^\\d+$/.test(s);\n", "regex", "looks like"), ("javascript", "const all = [...a, 1];\n", "spread", "everything in `a`"), ("tsx", "useEffect(() => { load(); }, [id]);\n", "effect", "whenever `id` changes"),
    ("python", "async def f():\n    x = await g()\n", "async", "waiting until it is ready"), ("python", "def f(a, seen=[]):\n    seen.append(a)\n", None, "created only once and then shared"), ("python", "raise ValueError('x')\n", "error", "Stop and report a problem"),
    ("java", "class A {\n  void f() {\n    try (Reader r = open()) {\n      r.read();\n    }\n  }\n}\n", "error", "close it again afterwards"), ("php", "<?php\necho $name;\n", None, "Show `$name` on the page"), ("sql", "SELECT name FROM users WHERE age > 18;\n", "query", "only where `age > 18`"),
    ("rust", "fn f() {\n    x.unwrap();\n}\n", None, "stops the program if there is no value"), ("javascript", "try { a(); } catch (err) { b(); }\n", "error", "the problem is called `err`"), ("go", "package a\nfunc f() {\n\tdefer f.Close()\n}\n", "defer", "when this function ends"),
]


@pytest.mark.parametrize("lang,src,idea,text", CONSTRUCTS)
def test_syntax_is_taught(lang, src, idea, text):
    ex = whole(lang, src)
    assert text in said(ex), said(ex)
    assert idea is None or idea in {c["id"] for c in ex["concepts"]}


def test_a_term_is_explained_where_it_first_appears():
    rows = whole("python", "for x in xs:\n    print(x)\nfor y in ys:\n    print(y)\n")["lines"]
    assert "A loop repeats" in rows[0]["text"] and "A loop repeats" not in rows[2]["text"]
    assert "A loop repeats" not in whole("python", "for x in xs:\n    print(x)\n", "advanced")["lines"][0]["text"]


def test_a_step_on_the_line_of_its_question_is_told():
    ex = whole("javascript", "function f(a) {\n  if (!a) return null;\n  if (a.n > 1) { b(); } else { c(); }\n  return a;\n}\n")
    assert ex["lines"][1]["text"].startswith("If `a` is false, empty or missing, hand back nothing") and "`else`" in ex["lines"][2]["text"]


def test_only_a_state_setter_changes_state():
    assert "redraw" not in said(whole("javascript", "setImmediate(run);\n"))
    assert "redraw the screen" in said(whole("tsx", "const [n, setN] = useState(0);\nsetN(2);\n"))


def test_levels_answer_different_questions():
    src = "class A {\n  async load(id) {\n    if (!id) return null;\n    const r = await this.api.get(id);\n    this.last = r;\n    return r;\n  }\n}\n"
    got = {lv: explain_selection("javascript", src.encode(), 2, 7, lv)["simple"] for lv in LEVELS}
    assert len(set(got.values())) == len(LEVELS) == 5
    assert "You give it `id`" in got["beginner"] and "Takes `id`" in got["intermediate"] and "suspension point" in got["advanced"] and "`this.last`" in got["advanced"] and "Depends, in this order, on `this.api.get`" in got["deep"]


PAGES = [
    ("html", '<nav>\n<a href="/x" class="b">Go <b>now</b></a>\n<img src="a.png">\n</nav>\n', ["The navigation", "A link to `/x`", "A picture, loaded from `a.png`", "no description"]),
    ("html", "{% for p in posts %}\n<h1>{{ p.title }}</h1>\n{% endfor %}\n", ["Repeats the part", "the value of `p.title`"]), ("html", '<p th:text="${name}">x</p>\n', ["replaced by the value of `${name}`"]),
    ("css", ".a > .b:hover {\n  color: red;\n  display: none;\n}\n@media (max-width: 600px) {\n  h1 { margin: 0; }\n}\n", ["marked `.b` inside `.a`, while the mouse is over it", "Text colour `red`", "Not shown at all", "up to `600px` wide", "every `<h1>`"]),
    ("json", '{"name": "shop", "tags": ["a", "b"], "on": true}\n', ['`name` is `"shop"`', "a list of 2", "switched on"]), ("yaml", "# hi\n# ho\nservices:\n  web:\n    image: x:1\n    ports:\n      - 80\n", ["A group of settings called `services`", "`image` is `x:1`", "`ports` is a list with one entry: `80`"]),
    ("toml", "[server]\nport = 80\n", ["settings called `server`", "`port` is `80`"]), ("markdown", "# Hi\n\nSome text.\n\n- a\n- b\n", ["A heading: `Hi`", "A paragraph of text", "A list with 2 points"]),
]


@pytest.mark.parametrize("lang,src,parts", PAGES)
def test_pages_styles_and_settings_are_described(lang, src, parts):
    ex = whole(lang, src)
    for p in parts:
        assert p in said(ex), said(ex)
    assert not ex["simple"].startswith("`") and all(a["end"] >= a["start"] for a in ex["lines"])


def test_template_text_is_shown_as_written():
    ex = whole("html", '<a href="{{ url }}">x</a>\n')
    assert "`{{ url }}`" in ex["simple"]


def test_details_that_real_code_showed_to_be_wrong():
    assert "text `\"One. Two\"` into `out`" in whole("python", "if a:\n    out.append(\"One. Two\")\n")["simple"], "a full stop inside a text does not end the sentence"
    assert all(x in said(whole("python", 'return n.endswith((".a", ".b", ".c", ".d", ".e"))\n')) for x in (".a", ".e"))
    assert whole("javascript", "res.set = res.header = function header(a) {\n  return a;\n};\n")["title"] == "Method header"
    assert "`self` has no attribute `x`" in said(whole("python", "if not hasattr(self, 'x'):\n    go()\n"))
    assert "remainder" not in said(whole("python", "x = 'a %s' % b\n", "intermediate"))
    both = whole("python", "def f(a):\n    if a:\n        return g(a)\n    return ''\n", "deep")["simple"]
    assert "Returns `g(a)` when `a` is true or not empty; otherwise `''`" in both and "Leaves early" not in both


def test_a_rust_comment_is_one_paragraph():
    pf = whole("rust", "/// Builds a command that can\n/// open the file. More.\npub fn f() {\n    g();\n}\n")
    assert "Builds a command that can open the file." in explain_selection("rust", b"/// Builds a command that can\n/// open the file. More.\npub fn f() {\n    g();\n}\n", 3, 5)["simple"], pf


def test_advanced_says_which_errors_escape():
    src = "def f(a):\n    return load(a)\n"
    assert "An error raised by `load` is not caught here" in whole("python", src, "advanced")["simple"]
    assert "not caught" not in whole("python", "def f(a):\n    try:\n        return load(a)\n    except KeyError:\n        return 1\n", "advanced")["simple"]


def test_go_declarations_and_names_that_are_defined_not_used():
    ex = whole("go", "package a\n\nvar (\n\tx = f()\n\ty = 2\n)\n\nvar name string\n")
    assert "Prepare 2 values: `x` and `y`" in said(ex) and "called `name`, of the type `string`" in said(ex)
    reads = {i["name"] for i in whole("python", "from a import b as c\nx = d\n")["inputs"]}
    assert reads == {"d"}


# ---- levels ------------------------------------------------------------------------------------
FUNCTIONS = [
    ("python", "def place(session, lines):\n    stock = reserve(session, lines)\n    if not stock:\n        raise Empty('x')\n    for s in stock:\n        s.count -= 1\n    try:\n        pay(stock)\n    except Failed as e:\n        undo(stock)\n    with open(p) as f:\n        f.write(stock)\n    session.last = stock\n    session.commit()\n    return stock\n"),
    ("javascript", "async function save(db, item) {\n  if (!item) return null;\n  const row = await db.get(item.id);\n  row.count += 1;\n  for (const t of item.tags) {\n    index(t, row);\n  }\n  await db.put(row);\n  return row;\n}\n"),
    ("java", "class A {\n  int run(List<Item> items) {\n    int total = 0;\n    for (Item i : items) {\n      total += i.price();\n    }\n    if (total > 10) {\n      throw new Big(total);\n    }\n    Order o = make(total);\n    store.save(o);\n    return total;\n  }\n}\n"),
    ("go", "package a\n\nfunc Load(p string) (*T, error) {\n\tf, err := open(p)\n\tif err != nil {\n\t\treturn nil, err\n\t}\n\tdefer f.Close()\n\tgo watch(p)\n\tt := parse(f)\n\tstore(t)\n\treturn t, nil\n}\n"),
    ("rust", "fn load(p: &str) -> Result<T, E> {\n    let f = open(p)?;\n    if f.is_empty() {\n        return Err(E::Empty);\n    }\n    for l in f.lines() {\n        check(l);\n    }\n    let t = parse(f);\n    Ok(t)\n}\n"),
    ("csharp", "class A {\n  int Run(List<int> xs) {\n    var n = Count(xs);\n    if (n == 0) {\n      return 0;\n    }\n    foreach (var x in xs) {\n      Use(x, n);\n    }\n    _last = n;\n    Save(n);\n    return n;\n  }\n}\n"),
    ("php", "<?php\nfunction run($xs) {\n  $n = count_all($xs);\n  if ($n === 0) {\n    throw new Exception('x');\n  }\n  foreach ($xs as $x) {\n    show($x);\n  }\n  $this->last = $n;\n  return $n;\n}\n"),
]


@pytest.mark.parametrize("lang,src", FUNCTIONS, ids=[x for x, _ in FUNCTIONS])
def test_every_level_adds_something_line_by_line(lang, src):
    start = next(i for i, ln in enumerate(src.splitlines(), 1) if re.search(r"\b(def|function|func|fn|int \w+\()", ln, re.I))
    end = len(src.splitlines()) - (lang in ("java", "csharp"))
    got = {lv: {r["start"]: r["text"] for r in explain_selection(lang, src.encode(), start, end, lv)["lines"]} for lv in LEVELS}
    for i, a in enumerate(LEVELS):
        for b in LEVELS[i + 1:]:
            shared = set(got[a]) & set(got[b])
            differ = sum(got[a][n] != got[b][n] for n in shared)
            assert differ >= 0.75 * len(shared) and len(shared) >= 7, f"{a} and {b} differ in {differ} of {len(shared)} lines"


def test_levels_of_the_sample_checkout_differ():
    src = (SAMPLE / "backend/app/services/checkout.py").read_bytes()
    a = at(src, "def place_order")
    rows = {lv: [r["text"] for r in explain_selection("python", src, a, a + 9, lv)["lines"]] for lv in LEVELS[1:]}
    for one, two in (("intermediate", "advanced"), ("advanced", "deep"), ("intermediate", "deep")):
        assert sum(x != y for x, y in zip(rows[one], rows[two], strict=True)) >= 8
    text = " ".join(rows["intermediate"])
    assert "needed again on line" in text and "is not caught" not in text


def test_a_name_in_the_next_function_is_another_name():
    src = "def f():\n    x = g()\n    h(x)\n\ndef k(x):\n    return x\n"
    assert "needed again on line 3." in " ".join(r["text"] for r in whole("python", src, "intermediate")["lines"])


@pytest.mark.parametrize("doc,joined", [("Take the wanted copies out of stock, or stop if there are not enough.", "takes the wanted copies out of stock, or stops if there are not enough"), ("Do the work.", "does the work"), ("Have a look.", "has a look"), ("Go home.", "goes home"),
                                        ("Copy files.", "copies files"), ("Fetch it.", "fetches it"), ("Returns the user.", "returns the user"), ("Validate and store the order.", "validates and stores the order"), ("Recursively walk the tree.", "recursively walks the tree"),
                                        ("The registered name.", ""), ("A helper for tests.", ""), ("Address of the user.", ""), ("Process the queue and list.", "processes the queue and list")])
def test_documentation_joins_a_sentence_only_when_it_fits(doc, joined):
    assert naming.clause(doc) == joined
    ex = explain_selection("python", b"x = stock(a)\n", 1, 1, "beginner", lambda name: doc if name == "stock" else "")
    assert (f"which {joined}" in ex["simple"]) if joined else "which" not in ex["simple"]


@pytest.mark.parametrize("src", ["a<" * 3000, "!" * 3000 + "a", "if (" + "!(" * 2000 + "a" + ")" * 2000 + ") b()", "a ? " * 2000 + "b" + " : c" * 2000, "-" * 3000 + "a"])
def test_nested_expressions_never_exhaust_the_stack(src):
    for lang in ("javascript", "typescript"):
        for level in LEVELS:
            assert explain_selection(lang, src.encode(), 1, 1, level)["simple"]


def test_a_route_with_its_function_written_in_place():
    ex = whole("javascript", "app.get('/users', function (req, res) {\n  res.send(all());\n});\n")
    assert "Answer GET requests to `/users`" in ex["simple"] and "run `res.send`" in ex["simple"].lower()


@pytest.mark.parametrize("lang,src", [("javascript", "function encryptPassword(p) {\n  return p;\n}\n"), ("python", "def is_valid(s):\n    return True\n")])
def test_the_only_line_counts_more_than_the_name(lang, src):
    for level in LEVELS:
        ex = whole(lang, src, level)
        assert "does one thing only" in ex["simple"] and "encrypts" not in said(ex) and "hecks whether" not in said(ex)


# ---- lines inside a text, long questions, calls as written -------------------------------------
DOC = 'def handle(self, e):\n    """Handles an error. More.\n\n    It is used here.\n    """\n    if isinstance(e, Http) and not self.trap(e):\n        return self.reply(self.ctx, e)\n    query = """\n      select 1\n    """\n    return query\n'


@pytest.mark.parametrize("lang,src,line,owner", [("python", DOC, 2, "`handle`"), ("python", DOC, 4, "`handle`"), ("python", DOC, 5, "`handle`"), ("java", "class A {\n  /**\n   * Handles an error. More.\n   * x\n   */\n  void handle() {\n  }\n}\n", 4, "`handle`"),
                                                 ("python", '"""Handles an error.\n\nmore\n"""\nx = 1\n', 3, "this file")])
def test_a_line_of_documentation_says_what_it_documents(lang, src, line, owner):
    ex = explain_selection(lang, src.encode(), line, line)
    assert f"belongs to the documentation of {owner}" in ex["simple"] and "“Handles an error.”" in ex["simple"]


def test_a_line_of_a_long_text_says_where_the_text_starts():
    for line in (9, 10):
        ex = explain_selection("python", DOC.encode(), line, line)
        assert "part of a longer text" in ex["simple"] and "starts on line 8" in ex["simple"]
    assert "Remember the text" in explain_selection("python", DOC.encode(), 8, 10)["simple"], "the whole statement is still explained"


def test_a_question_with_several_parts_is_quoted_and_taken_apart():
    row = next(r["text"] for r in whole("python", DOC)["lines"] if r["start"] == 6)
    assert "`isinstance(e, Http) and not self.trap(e)`" in row and "both of these hold: `e` is a kind of `Http`; `self.trap(e)` says no" in row
    either = whole("javascript", "if (a || b.has(1) || !c) {\n  go();\n}\n")["lines"][0]["text"]
    assert "at least one of these holds" in either and "`b.has(1)` says yes" in either


def test_programmers_see_calls_as_written():
    for level in LEVELS[1:]:
        assert "Return `self.reply(self.ctx, e)`" in " ".join(r["text"] for r in whole("python", DOC, level)["lines"])


def test_removing_an_entry_and_copying_an_object():
    text = said(whole("javascript", "const o = { a: 1, ...rest };\ndelete o.b;\n"))
    assert "Remove `o.b`" in text and "together with everything in `rest`" in text


def test_what_the_author_wrote_is_quoted():
    src = b"""def find(name):
    # Empty means: show everybody.
    # Agreed with support in 2020.
    if not name:
        name = ""  # broadest possible search
    x = 1  # type: ignore
    # ----------
    return name
"""
    ex = explain_selection("python", src, 1, 8, "beginner")
    rows = {r["start"]: r for r in ex["lines"]}
    assert "Empty means: show everybody. Agreed with support in 2020." in rows[2]["text"] and rows[2]["end"] == 3 and 3 not in rows
    assert "The author adds: \u201cbroadest possible search\u201d" in rows[5]["text"]
    assert "ignore" not in rows[6]["text"] and "separates parts" in rows[7]["text"]
    assert "Comment: \u201cEmpty means" in explain_selection("python", src, 1, 8, "advanced")["lines"][1]["text"]


def test_a_question_inside_a_question_is_short():
    src = b"if isinstance(e, KeyError) and (self.debug or self.config['TRAP']):\n    x = 1\n"
    text = explain_selection("python", src, 1, 2, "beginner")["lines"][0]["text"]
    assert "at least one of `self.debug` and `self.config['TRAP']` says yes" in text


# ---- Elixir and Solidity, which are read by the form of their lines -----------------------------------
def test_elixir_line_by_line():
    source = b"""defmodule Shop.Orders do
  alias Shop.{Repo, Order}
  # Two notes
  # that belong together
  def get(%Order{id: id}, opts \\\\ []) when is_integer(id) do
    order = Repo.get(Order, id)
    case order do
      nil -> {:error, :missing}
      _ -> order |> tidy() |> Enum.map(&show/1)
    end
  end
  defp tidy(order), do: order
end
"""
    ex = explain_selection("elixir", source, 1, 13, "advanced")
    said = {r["start"]: r["text"] for r in ex["lines"]}
    assert ex["title"] == "Module Orders" and said[2] == "Let `Repo` and `Order` of `Shop` be called by these short names."
    assert said[3] == "A note for people: Two notes that belong together" and 4 not in said
    assert "called `get`" in said[5] and "`[]` when it is left out" in said[5] and "only used when `is_integer(id)`" in said[5]
    assert said[6] == "Read one record of `Order` from the database by its key; the result is `nil` when there is none, and call the result `order`."
    assert said[8].startswith("When it is `nil`, the result is") and "In every other case" in said[9] and "make a new list" in said[9]
    assert "only this module can use" in said[12] and "Run `def`" not in " ".join(said.values())


def test_solidity_line_by_line():
    source = b"""contract Token is IToken {
    mapping(address => uint256) public balances;
    /**
     * Moves an amount.
     */
    function move(address to, uint256 value) external payable onlyOwner returns (bool) {
        require(balances[msg.sender] >= value, "too little");
        unchecked { balances[to] += value; }
        balances[to] += value;
        emit Moved(to, value);
        if (value == 0) revert Nothing();
        return true;
    }
}
"""
    ex = explain_selection("solidity", source, 1, 14, "beginner")
    said = {r["start"]: r["text"] for r in ex["lines"]}
    assert ex["title"] == "Contract Token" and "for each `address` it holds `uint256`" in said[2] and said[3] == "A note for people: Moves an amount."
    assert "called from outside the contract" in said[6] and "can receive ether" in said[6] and "First `onlyOwner` has to allow it" in said[6]
    assert said[7].startswith("Go on only if `balances[msg.sender] >= value`. Otherwise everything done so far in this call is undone")
    assert said[9].startswith("Add `value` to `balances[to]`") and "Report `Moved`" in said[10] and "with the error `Nothing`" in said[11] and said[12].startswith("Finish, and hand back `true`.")
    assert explain_selection("solidity", source, 14, 14)["title"] == "Closing line" and explain_selection("elixir", b"\n\n", 1, 1)["title"] == "Empty line"


def test_a_summary_does_not_point_to_steps_that_are_not_there():
    source = b"contract A {\n    function pay(uint256 n) public {\n        if (n == 0) {\n            revert Nothing();\n        }\n        total += n;\n    }\n    /// Moves it\n    /// at once. More.\n    function go() public { run(); }\n}\n"
    ex = explain_selection("solidity", source, 2, 7, "beginner")
    assert "below" not in ex["simple"] and "If `n == 0`: stop and undo everything" in ex["simple"] and "Add `n` to `total`" in ex["simple"]
    assert explain_selection("solidity", source, 10, 10, "beginner")["simple"] == "The source says: \u201cMoves it at once.\u201d"

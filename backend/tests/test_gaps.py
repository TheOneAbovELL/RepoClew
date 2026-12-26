"""Constructs that were once missed or led to the wrong place."""

from __future__ import annotations

import pytest
from test_linking import Graph


def routes(g: Graph) -> set[tuple[str, str]]:
    return {(f"{e.method} {e.path}", g.name(e.handler)) for e in g.linked.endpoints}


RUST = "struct Item;\nimpl Item { fn price_of(&self) -> u32 { 1 } }\nstruct Other;\nimpl Other { fn price_of(&self) -> u32 { 2 } }\nenum Kind { One(Item), Two { inner: Other } }\nstruct Shop { items: Vec<Item>, kind: Kind }\n"


@pytest.mark.parametrize("body,target", [
    ("fn go(k: Kind) { match k { Kind::One(a) => { a.price_of(); } _ => {} } }", "Item"),
    ("fn go(k: Kind) { if let Kind::Two { inner } = k { inner.price_of(); } }", "Other"),
    ("fn go(x: Option<Item>) { match x { Some(a) => { a.price_of(); } None => {} } }", "Item"),
    ("fn go(x: Option<Item>) { if let Some(a) = x { a.price_of(); } }", "Item"),
    ("fn go(xs: Vec<Item>) { for a in xs.iter() { a.price_of(); } }", "Item"),
    ("fn go(xs: &[Item]) { for a in xs { a.price_of(); } }", "Item"),
    ("fn go(xs: Vec<Item>) { xs.iter().for_each(|a| { a.price_of(); }); }", "Item"),
    ("fn go(xs: Vec<Item>) -> u32 { xs.iter().map(|a| a.price_of()).sum() }", "Item"),
    ("fn go(f: impl Fn(u32)) { let g = |a: &Item| a.price_of(); }", "Item"),
    ("impl Shop { fn go(&self) { for a in &self.items { a.price_of(); } } }", "Item"),
])
def test_rust_types_from_patterns_iterators_and_closures(body, target):
    g = Graph({"src/lib.rs": RUST + body + "\n"})
    caller = "Shop.go" if "impl Shop" in body else "go"
    assert set(g.to(caller)) == {f"src/lib.rs:{target}.price_of"}


def test_a_decorator_over_several_lines_is_shown_where_it_begins():
    g = Graph({"m.py": "def retry(times, wait):\n    return lambda f: f\n\n\n@retry(\n    times=3,\n    wait=2,\n)\ndef go():\n    pass\n"})
    assert [(e.line, g.name(e.src_symbol)) for e in g.linked.edges if e.kind == "references"] == [(5, "go")]


def test_an_import_inside_a_function_stays_there():
    files = {"a.py": "def load(): pass\n", "b.py": "def load(): pass\n"}
    g = Graph(files | {"m.py": "def one():\n    from a import load\n    load()\n\n\ndef two():\n    from b import load\n    load()\n\n\ndef three():\n    load()\n"})
    assert (g.to("one"), g.to("two"), g.to("three")) == ({"a.py:load": 1.0}, {"b.py:load": 1.0}, {})
    g = Graph(files | {"m.py": "from a import load\n\n\ndef one():\n    from b import load\n    load()\n\n\ndef two():\n    load()\n"})
    assert (g.to("one"), g.to("two")) == ({"b.py:load": 1.0}, {"a.py:load": 1.0})


def test_nested_blueprints():
    g = Graph({"app.py": "from flask import Flask\nfrom shop import shop\napp = Flask(__name__)\napp.register_blueprint(shop, url_prefix='/shop')\n",
               "shop.py": "from flask import Blueprint\nfrom items import items\nshop = Blueprint('shop', __name__)\nshop.register_blueprint(items)\n\n@shop.route('/')\ndef home(): pass\n",
               "items.py": "from flask import Blueprint\nitems = Blueprint('items', __name__, url_prefix='/items')\ndeep = Blueprint('deep', __name__)\nitems.register_blueprint(deep, url_prefix='/deep')\n\n@items.route('/<int:id>')\ndef item(id): pass\n\n@deep.route('/x')\ndef x(): pass\n"})
    assert routes(g) == {("GET /shop", "home"), ("GET /shop/items/{id}", "item"), ("GET /shop/items/deep/x", "x")}


@pytest.mark.parametrize("call,line", [
    ("put(1)", 2), ("put(\"a\")", 3), ("put(item)", 4), ("put(new Item())", 4), ("put(name)", 3), ("put(count)", 2), ("put(names)", 5), ("put(item.label())", 3), ("put(this.size)", 2), ("put((Item) other)", 4), ("put(\"a\" + 1)", 3), ("put(count == 1)", 6),
])
def test_java_overloads_are_told_apart_by_type(call, line):
    g = Graph({"A.java": "class A {\n  void put(int n) {}\n  void put(String s) {}\n  void put(Item i) {}\n  void put(List<String> l) {}\n  void put(boolean b) {}\n  int size;\n  void go(Item item, String name, int count, List<String> names, Object other) {\n    " + call + ";\n  }\n}\nclass Item { String label() { return \"\"; } }\n"})
    lines = {g.files["A.java"].symbols[e.dst_symbol[1]].start_line for e in g.linked.edges if e.kind == "calls" and g.name(e.src_symbol) == "A.go" and g.name(e.dst_symbol) == "A.put"}
    assert lines == {line}


EXPRESS = {"package.json": '{"name": "express"}', "index.js": "module.exports = require('./lib/express');\n", "lib/express.js": "exports = module.exports = createApplication;\nvar req = require('./request');\nvar res = require('./response');\nfunction createApplication() { var app = function () {}; app.request = Object.create(req); return app; }\n",
           "lib/response.js": "var res = Object.create(http.ServerResponse.prototype);\nmodule.exports = res;\nres.send = function send(body) { this.set('x', 1); return this; };\nres.render = function render(v) {};\nres.set = function (a, b) {};\nres.json = function json(o) { return this.send(o); };\n",
           "lib/request.js": "var req = Object.create(http.IncomingMessage.prototype);\nmodule.exports = req;\nreq.get = function header(name) {};\nreq.accepts = function () {};\n"}


def test_express_responses_reach_their_own_methods():
    g = Graph(EXPRESS | {"test/a.js": "var express = require('..');\nvar app = express();\napp.get('/', function (req, res) {\n  res.send('x');\n  res.render('v');\n  req.get('Host');\n});\napp.use(function mark(req, res, next) { res.json({}); });\nclient.send('x');\n"})
    rows = [e for e in g.linked.edges if e.kind == "calls" and e.src_file == "test/a.js" and e.dst_file in ("lib/response.js", "lib/request.js")]
    assert sorted((g.files[e.dst_file].symbols[e.dst_symbol[1]].name, e.line) for e in rows) == [("get", 6), ("json", 8), ("render", 5), ("send", 4)]
    assert all(e.confidence < 0.95 for e in rows), "what the framework passes in is an inference"


def test_subdomains_are_kept_apart():
    g = Graph({"app.py": "app = Flask(__name__)\n\n@app.route('/', subdomain='admin')\ndef admin(): pass\n\n@app.route('/')\ndef home(): pass\n", "tests/test_app.py": "from app import app\n\ndef test_home(client):\n    client.get('/')\n\ndef test_admin(client):\n    client.get('/', 'http://admin.x.org')\n"})
    assert routes(g) == {("GET /", "admin"), ("GET /", "home")} and set(g.to("test_home", "requests")) == {"app.py:home"} and g.to("test_admin", "requests") == {}


def test_a_request_to_django_names_the_file_of_the_view():
    g = Graph({"manage.py": "", "shop/__init__.py": "", "shop/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('orders/', views.orders)]\n", "shop/views.py": "def orders(request): pass\n", "web/a.js": "function load() { fetch('/orders/'); }\n"})
    assert set(g.to("load", "requests")) == {"shop/views.py:orders"}


def test_callbacks_that_matter_are_symbols():
    g = Graph({"a.test.js": "import { add } from './a';\ndescribe('add', () => {\n  it('adds two numbers', () => {\n    add(1);\n  });\n  beforeEach(() => add(0));\n});\nbutton.addEventListener('click', () => add(2));\n[1].map(x => add(x));\n", "a.js": "export const add = (a) => a;\n"})
    names = {s.name for s in g.files["a.test.js"].symbols}
    assert {"adds two numbers", "on click"} <= names and not any("map" in n for n in names)
    assert set(g.to("adds two numbers")) == {"a.js:add"} and set(g.to("adds two numbers", "tests")) == {"a.js:add"}

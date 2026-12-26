"""Ways of writing that unfamiliar repositories use: indirect exports, wrapped functions, routes built from parts."""

from __future__ import annotations

import pytest
from test_linking import Graph


def routes(g: Graph) -> set[tuple[str, str]]:
    return {(f"{e.method} {e.path}", g.name(e.handler)) for e in g.linked.endpoints}


# ---- modules that only pass others on ------------------------------------------------------------
PETS = {"services/pets.js": "exports.load = function () {};\n", "services/pets.mjs": ""}
USE = "function go() { pets.load(); }\n"
BARRELS = {
    "property of module.exports": ("module.exports.pets = require('./pets');\n", "const { pets } = require('./services');\n" + USE),
    "property of exports": ("exports.pets = require('./pets');\n", "const { pets } = require('./services');\n" + USE),
    "object": ("const others = require('./others');\nmodule.exports = { pets: require('./pets'), ...others };\n", "const { pets } = require('./services');\n" + USE),
    "object of names": ("const pets = require('./pets');\nmodule.exports = { pets };\n", "const { pets } = require('./services');\n" + USE),
    "whole object": ("module.exports.pets = require('./pets');\n", "const services = require('./services');\nfunction go() { services.pets.load(); }\n"),
    "renamed": ("exports.pets = require('./pets');\n", "const { pets: animals } = require('./services');\nfunction go() { animals.load(); }\n"),
    "member of require": ("exports.pets = require('./pets');\n", "const pets = require('./services').pets;\n" + USE),
    "export star as": ("export * as pets from './pets';\n", "import { pets } from './services';\n" + USE),
    "import, then export": ("import * as pets from './pets';\nexport { pets };\n", "import { pets } from './services';\n" + USE),
    "spread": ("module.exports = { ...require('./pets') };\n", "const { load } = require('./services');\nfunction go() { load(); }\n"),
}


@pytest.mark.parametrize("way", BARRELS)
def test_a_module_reached_through_another_one(way):
    index, use = BARRELS[way]
    g = Graph({"services/index.js": index, "services/pets.js": "exports.load = function () {};\n", "services/others.js": "exports.x = 1;\n", "main.js": use})
    assert set(g.to("go")) == {"services/pets.js:load"}


def test_default_exports_passed_on_under_a_name():
    files = {"services/pets.js": "export default class Pets { static load() {} }\n", "main.js": "import { Pets } from './services';\nfunction go() { Pets.load(); }\n"}
    for index in ("export { default as Pets } from './pets';\n", "import Pets from './pets';\nexport { Pets };\n"):
        assert set(Graph(files | {"services/index.js": index}).to("go")) == {"services/pets.js:Pets.load"}


def test_python_packages_that_pass_modules_on():
    files = {"services/pets.py": "def load(): pass\n", "main.py": "from services import pets\nimport services\n\ndef go():\n    pets.load()\n\ndef far():\n    services.pets.load()\n"}
    for init in ("from . import pets\n", "from .pets import *\nfrom . import pets as pets\n", ""):
        g = Graph(files | {"services/__init__.py": init})
        assert set(g.to("go")) == {"services/pets.py:load"} and (not init or set(g.to("far")) == {"services/pets.py:load"})
    g = Graph({"app/__init__.py": "from .core import pets as animals\n", "app/core/__init__.py": "", "app/core/pets.py": "def load(): pass\n", "main.py": "from app import animals\n\ndef go():\n    animals.load()\n"})
    assert set(g.to("go")) == {"app/core/pets.py:load"}


# ---- functions inside a call ---------------------------------------------------------------------
@pytest.mark.parametrize("src,name", [
    ("const show = wrap(async (q, r) => { load(); });\n", "show"), ("const show = catchAsync(async function (q, r) { load(); });\n", "show"), ("exports.show = asyncHandler(async (q, r) => { load(); });\n", "show"),
    ("module.exports.show = wrap(log, async (q, r) => { load(); });\n", "show"), ("export const show = debounce(() => load(), 100);\n", "show"), ("const show = lib.wrap(outer((q) => { load(); }));\n", "show"),
    ("const show = useCallback(() => { load(); }, []);\n", "show"), ("export const show = createAsyncThunk('pets/show', async () => { load(); });\n", "show"), ("class A {\n  show = wrap(async () => { load(); });\n}\n", "A.show"),
    ("const api = {\n  show: wrap(async () => { load(); }),\n};\n", "api.show"), ("export default wrap(async function show() { load(); });\n", "show"), ("const slice = createSlice({ name: 'x', reducers: { show(state) { load(); } } });\n", "slice.show"),
])
def test_a_wrapped_function_keeps_its_name(src, name):
    g = Graph({"a.js": "function load() {}\n" + src})
    assert set(g.to(name)) >= {"a.js:load"} and "a.js:load" not in g.to("")


def test_a_list_that_is_computed_is_not_a_function():
    g = Graph({"a.js": "function load(x) {}\nconst all = xs.map(x => load(x));\nconst timer = setTimeout(() => load(1), 5);\nconst p = new Promise(r => load(r));\nconst app = createApp(() => load(1));\n"})
    assert all(s.kind == "variable" for s in g.files["a.js"].symbols if s.name in ("all", "timer", "p", "app"))


# ---- routes built from parts ---------------------------------------------------------------------
ROUTER = {"pets.js": "const router = require('express').Router();\nrouter.get('/:id', show);\nfunction show() {}\nmodule.exports = router;\n", "users.js": "const router = require('express').Router();\nrouter.get('/me', me);\nfunction me() {}\nmodule.exports = router;\n"}
TABLES = {
    "forEach": "const table = [{ path: '/pets', route: pets }, { path: '/users', route: users }];\ntable.forEach((r) => { router.use(r.path, r.route); });\n",
    "inline": "[{ path: '/pets', route: pets }, { path: '/users', route: users }].forEach(r => router.use(r.path, r.route));\n",
    "for of": "const table = [{ path: '/pets', route: pets }, { path: '/users', route: users }];\nfor (const r of table) router.use(r.path, r.route);\n",
    "destructured": "const table = [{ path: '/pets', route: pets }, { path: '/users', route: users }];\ntable.forEach(({ path, route }) => router.use(path, route));\n",
}


@pytest.mark.parametrize("way", TABLES)
def test_routers_listed_in_a_table(way):
    index = "const router = require('express').Router();\nconst pets = require('./pets');\nconst users = require('./users');\n" + TABLES[way] + "module.exports = router;\n"
    g = Graph(ROUTER | {"index.js": index, "app.js": "const app = require('express')();\napp.use('/v1', require('./index'));\n"})
    assert routes(g) == {("GET /v1/pets/{id}", "show"), ("GET /v1/users/me", "me")}


UNKNOWN = {
    "express, prefix computed": ROUTER | {"app.js": "const app = require('express')();\nconst pets = require('./pets');\napp.use(config.base, pets);\n"},
    "express, never mounted": ROUTER,
    "fastapi": {"a.py": "from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/x')\ndef x(): pass\n", "main.py": "from fastapi import FastAPI\nfrom a import router\napp = FastAPI()\napp.include_router(router, prefix=settings.API)\n"},
    "flask": {"a.py": "from flask import Blueprint\nbp = Blueprint('a', __name__)\n\n@bp.route('/x')\ndef x(): pass\n", "main.py": "from flask import Flask\nfrom a import bp\napp = Flask(__name__)\napp.register_blueprint(bp, url_prefix=PREFIX)\n"},
    "gin": {"a.go": "package main\n\nfunc add(base string) {\n\tr := gin.New()\n\tg := r.Group(base)\n\tg.GET(\"/x\", x)\n}\n\nfunc x(c *gin.Context) {}\n"},
    "django": {"site/urls.py": "from django.urls import path, include\nurlpatterns = [path(settings.BASE, include('shop.urls'))]\n", "shop/__init__.py": "", "shop/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('x', views.x)]\n", "shop/views.py": "def x(r): pass\n"},
}


@pytest.mark.parametrize("way", UNKNOWN)
def test_an_address_with_an_unknown_prefix_is_not_certain(way):
    g = Graph(UNKNOWN[way])
    assert g.linked.endpoints and all(e.confidence < 0.95 and e.note for e in g.linked.endpoints)


def test_a_known_address_is_certain():
    g = Graph({"main.py": "from fastapi import FastAPI\nfrom a import router\napp = FastAPI()\napp.include_router(router)\n\n@app.get('/y')\ndef y(): pass\n", "a.py": "from fastapi import APIRouter\nrouter = APIRouter(prefix='/a')\n\n@router.get('/x')\ndef x(): pass\n"})
    assert {(e.path, e.confidence, e.note) for e in g.linked.endpoints} == {("/y", 1.0, ""), ("/a/x", 1.0, "")}


RUST_WEB = {
    "actix": ("fn main() {\n    App::new()\n        .route(\"/\", web::get().to(home))\n        .service(web::scope(\"/api\")\n            .route(\"/pets\", web::post().to(add))\n            .service(web::resource(\"/pets/{id}\").route(web::get().to(show)).route(web::delete().to(drop_it)))\n            .service(listed))\n        .configure(more);\n}\n\n"
              "fn more(cfg: &mut web::ServiceConfig) {\n    cfg.service(web::resource(\"/more\").to(extra));\n}\n\n#[get(\"/listed\")]\nasync fn listed() {}\nasync fn home() {}\nasync fn add() {}\nasync fn show() {}\nasync fn drop_it() {}\nasync fn extra() {}\n",
              {("GET /", "home"), ("POST /api/pets", "add"), ("GET /api/pets/{id}", "show"), ("DELETE /api/pets/{id}", "drop_it"), ("ANY /more", "extra"), ("GET /api/listed", "listed")}),
    "axum": ("fn app() -> Router {\n    let pets = Router::new().route(\"/\", get(list).post(add)).route(\"/:id\", get(show));\n    Router::new().route(\"/\", get(home)).nest(\"/pets\", pets).nest(\"/users\", users())\n}\n\nfn users() -> Router {\n    Router::new().route(\"/me\", axum::routing::get(me))\n}\n\n"
             "async fn home() {}\nasync fn list() {}\nasync fn add() {}\nasync fn show() {}\nasync fn me() {}\n",
             {("GET /", "home"), ("GET /pets", "list"), ("POST /pets", "add"), ("GET /pets/{id}", "show"), ("GET /users/me", "me")}),
    "rocket": ("#[get(\"/<id>\")]\nfn show(id: u32) {}\n\n#[post(\"/\", data = \"<pet>\")]\nfn add(pet: Pet) {}\n\n#[launch]\nfn rocket() -> _ {\n    rocket::build().mount(\"/pets\", routes![show, add])\n}\n", {("GET /pets/{id}", "show"), ("POST /pets", "add")}),
}


@pytest.mark.parametrize("framework", RUST_WEB)
def test_rust_web_frameworks(framework):
    src, expected = RUST_WEB[framework]
    assert routes(Graph({"src/main.rs": src})) == expected


def test_rust_names_passed_on_by_a_module():
    g = Graph({"src/main.rs": "mod auth;\nmod web;\nfn main() {}\n", "src/auth/mod.rs": "mod check;\npub use check::verify;\npub use self::check::Token;\n", "src/auth/check.rs": "pub async fn verify(c: u8) {}\npub struct Token;\nimpl Token { pub fn renew_it() {} }\n",
               "src/web.rs": "use crate::auth::verify;\nuse crate::auth::{self, Token};\n\nasync fn go(c: u8) { match verify(c).await { _ => {} } }\nasync fn far(c: u8) { auth::verify(c).await; crate::auth::verify(c).await; Token::renew_it(); }\n"})
    assert set(g.to("go")) == {"src/auth/check.rs:verify"} and set(g.to("far")) == {"src/auth/check.rs:verify", "src/auth/check.rs:Token.renew_it"}


GO = {
    "gin": ("r := gin.New()\n\tg := r.Group(\"/pets\")\n\tg.GET(\"\", list)\n\tr.Group(\"/user\").Use(need).POST(\"\", add)\n\tr.Group(\"/deep\").Group(\"/er\").GET(\"/x\", x)\n", {("GET /pets", "list"), ("POST /user", "add"), ("GET /deep/er/x", "x")}),
    "echo": ("e := echo.New()\n\tg := e.Group(\"/pets\")\n\tg.GET(\"\", list)\n\te.Group(\"/user\", need).POST(\"\", add)\n\te.GET(\"/x\", x)\n", {("GET /pets", "list"), ("POST /user", "add"), ("GET /x", "x")}),
    "fiber": ("app := fiber.New()\n\tg := app.Group(\"/pets\")\n\tg.Get(\"\", list)\n\tapp.Group(\"/user\").Post(\"/\", add)\n\tapp.Get(\"/x\", x)\n", {("GET /pets", "list"), ("POST /user", "add"), ("GET /x", "x")}),
    "chi": ("r := chi.NewRouter()\n\tr.Route(\"/pets\", func(r chi.Router) {\n\t\tr.Get(\"/\", list)\n\t\tr.With(need).Post(\"/\", add)\n\t})\n\tr.Get(\"/x\", x)\n", {("GET /pets", "list"), ("POST /pets", "add"), ("GET /x", "x")}),
}


@pytest.mark.parametrize("framework", GO)
def test_go_groups_with_empty_paths_and_chains(framework):
    body, expected = GO[framework]
    src = "package main\n\nfunc main() {\n\t" + body + "}\n\nfunc list(c C) {}\nfunc add(c C) {}\nfunc x(c C) {}\nfunc need(c C) {}\n"
    assert routes(Graph({"main.go": src})) == expected


def test_a_map_or_a_client_is_not_a_route():
    g = Graph({"main.go": "package main\n\nfunc main() {\n\tcache.Get(\"\", load)\n\tclient.Post(\"/x\", body)\n\th.Get(\"\")\n}\n\nfunc load() {}\n"})
    assert not g.linked.endpoints


def test_aspnet_addresses():
    g = Graph({"PetController.cs": "[Route(\"[controller]/[action]\")]\npublic class PetController : Controller {\n  [HttpGet]\n  public void MyPets() {}\n  [HttpGet(\"{id}\")]\n  public void One(int id) {}\n  [HttpPost(\"~/import\")]\n  public void Import() {}\n}\n",
               "ShopController.cs": "[Area(\"admin\")]\n[Route(\"[area]/[controller]\")]\npublic class ShopController : ControllerBase {\n  [HttpGet(\"list\")]\n  public void List() {}\n  [HttpDelete]\n  [Route(\"[action]/{id:int}\")]\n  public void Drop(int id) {}\n  [HttpGet, Route(\"both\")]\n  public void Both() {}\n}\n",
               "Plain.cs": "[ApiController]\n[Route(\"api/[controller]\")]\npublic class ItemsController {\n  [HttpGet(Name = \"GetItems\")]\n  public void All() {}\n}\n"})
    assert routes(g) == {("GET /Pet/MyPets", "PetController.MyPets"), ("GET /Pet/One/{id}", "PetController.One"), ("POST /import", "PetController.Import"), ("GET /admin/Shop/list", "ShopController.List"),
                         ("DELETE /admin/Shop/Drop/{id}", "ShopController.Drop"), ("GET /admin/Shop/both", "ShopController.Both"), ("GET /api/Items", "ItemsController.All")}


# ---- names that every program uses ------------------------------------------------------------------
@pytest.mark.parametrize("path,define,use", [
    ("a.rb", "class Bag\n  def {n}\n  end\nend\n", "def go(x)\n  x.{n}\nend\n"), ("a.py", "class Bag:\n    def {n}(self): pass\n", "def go(x):\n    x.{n}()\n"), ("a.js", "class Bag { {n}() {} }\n", "function go(x) { x.{n}(); }\n"),
    ("A.java", "class Bag { void {n}() {} }\n", "class U { void go() { make().{n}(); } }\n"), ("a.go", "package a\ntype Bag struct{}\nfunc (b Bag) {n}() {}\n", "package b\nfunc go1(x any) { x.{n}() }\n"),
    ("a.rs", "struct Bag;\nimpl Bag { fn {n}(&self) {} }\n", "fn go(x: impl T) { x.{n}(); }\n"), ("a.php", "<?php\nclass Bag { function {n}() {} }\n", "<?php\nfunction go($x) { $x->{n}(); }\n"), ("A.cs", "class Bag { void {n}() {} }\n", "class U { void go(dynamic x) { x.{n}(); } }\n"),
])
def test_a_common_name_is_no_evidence(path, define, use):
    ext = path.rsplit(".", 1)[1]
    common = {"rb": ["empty?", "size", "each_with_index", "strip", "freeze"], "py": ["startswith", "setdefault", "lower", "readline"], "js": ["addEventListener", "toFixed", "getTime", "preventDefault"], "java": ["isEmpty", "getName", "hashCode", "containsKey"],
              "go": ["String", "Close", "Unlock", "Format"], "rs": ["to_string", "is_empty", "unwrap_or", "to_owned", "as_str"], "php": ["getMessage", "format", "fetchAll"], "cs": ["ToString", "Dispose", "ToList", "ContainsKey"]}[ext]
    for name in common:
        g = Graph({f"one/{path}": define.replace("{n}", name), f"two/{path}": use.replace("{n}", name)})
        assert not [e for e in g.linked.edges if e.kind == "calls"], name
    g = Graph({f"one/{path}": define.replace("{n}", "settleInvoice"), f"two/{path}": use.replace("{n}", "settleInvoice")})
    assert [e.confidence for e in g.linked.edges if e.kind == "calls"] == [0.6]


def test_programs_in_bin_are_source():
    g = Graph({"bin/tool.js": "#!/usr/bin/env node\nfunction main() {}\nmain();\n", "bin/run": "#!/usr/bin/env python3\ndef go():\n    pass\n"})
    assert {s.name for s in g.files["bin/tool.js"].symbols} == {"main"} and {s.name for s in g.files["bin/run"].symbols} == {"go"}
    assert [(e.file, e.kind) for e in g.linked.entry_points] == [("bin/tool.js", "program")]


def test_a_blueprint_that_a_factory_imports():
    g = Graph({"shop/__init__.py": "from flask import Flask\n\ndef create_app():\n    app = Flask(__name__)\n    from . import auth\n    from .cart import bp as cart\n    app.register_blueprint(auth.bp)\n    app.register_blueprint(cart, url_prefix='/cart')\n    return app\n",
               "shop/auth.py": "from flask import Blueprint\nbp = Blueprint('auth', __name__, url_prefix='/auth')\n\n@bp.route('/login')\ndef login(): pass\n", "shop/cart.py": "from flask import Blueprint\nbp = Blueprint('cart', __name__)\n\n@bp.route('/')\ndef show(): pass\n"})
    assert {(e.path, e.confidence) for e in g.linked.endpoints} == {("/auth/login", 1.0), ("/cart", 1.0)}


# ---- found while reading real handlers ---------------------------------------------------------------
@pytest.mark.parametrize("settings,expected", [
    ("MIDDLEWARE = []\nPASSWORD_HASHERS = [\n    'django.contrib.auth.hashers.MD5PasswordHasher',\n]\n", []),
    ("MIDDLEWARE = ['a.One', 'a.Two']\nOTHER = ['x.No']\n", ["a.One", "a.Two"]),
    ("MIDDLEWARE = (\n    'a.One',\n    # 'a.Off',\n    'a.Two',\n)\n", ["a.One", "a.Two"]),
    ("MORE = ['a.Two']\nMIDDLEWARE = ['a.One'] + MORE + ['a.Three']\n", ["a.One", "a.Two", "a.Three"]),
    ("MIDDLEWARE = ['a.One']\nif DEBUG:\n    MIDDLEWARE += ['a.Two']\nMIDDLEWARE.insert(0, 'a.Zero')\nMIDDLEWARE.append('a.Three')\n", ["a.Zero", "a.One", "a.Two", "a.Three"]),
    ("MIDDLEWARE = [*BASE, 'a.One']\n", ["a.One"]),
])
def test_django_middleware_is_read_as_a_list(settings, expected):
    files = {"site/settings.py": settings, "site/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('x', views.x)]\n", "site/views.py": "def x(r): pass\n", "site/__init__.py": ""}
    assert [e.label for e in Graph(files).linked.edges if e.kind == "guards"] == expected


def test_django_settings_split_over_files():
    files = {"site/settings/base.py": "MIDDLEWARE = ['a.One', 'a.Two']\n", "site/settings/dev.py": "from .base import *\nMIDDLEWARE += ['a.Debug']\n", "site/settings/prod.py": "from .base import *\nMIDDLEWARE = ['a.One', 'a.Two', 'a.Cache']\n",
             "site/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('x', views.x)]\n", "site/views.py": "def x(r): pass\n", "site/__init__.py": ""}
    assert [e.label for e in Graph(files).linked.edges if e.kind == "guards"] == ["a.One", "a.Two", "a.Debug", "a.Cache"]


HIDDEN = {
    "javascript": ("a.js", "function count(x) {}\nfunction use(x) {}\nfunction go() { User.count(function (err, count) { use(count); count(); }); count(1); }\n"),
    "arrow": ("a.js", "function count(x) {}\nfunction use(x) {}\nfunction go() { load(count => { use(count); count(); }); load(({ count }) => count()); count(1); }\n"),
    "typescript": ("a.ts", "function count(x: number) {}\nfunction use(x: any) {}\nfunction go() { load((count: () => void) => { use(count); count(); }); count(1); }\n"),
    "python": ("a.py", "def count(x): pass\ndef use(x): pass\ndef go():\n    load(lambda count: use(count))\n    load(lambda count: count())\n    count(1)\n"),
    "ruby": ("a.rb", "def count(x)\nend\ndef use(x)\nend\ndef go\n  load { |count| use(count) }\n  count(1)\nend\n"),
    "go": ("a.go", "package a\nfunc count(x int) {}\nfunc use(x any) {}\nfunc run() {\n\tload(func(count func()) { use(count); count() })\n\tcount(1)\n}\n"),
    "rust": ("a.rs", "fn count(x: u8) {}\nfn using(x: u8) {}\nfn go() { load(|count| { using(count); count() }); count(1); }\n"),
    "kotlin": ("a.kt", "fun count(x: Int) {}\nfun use2(x: Any) {}\nfun go() { load { count -> use2(count) }\n count(1) }\n"),
    "java": ("A.java", "class A { void count(int x) {} void use(Object x) {} void go() { load(count -> use(count)); count(1); } }\n"),
    "csharp": ("A.cs", "class A { void Count(int x) {} void Use(object x) {} void Go() { Load(Count => { Use(Count); Count(); }); Count(1); } }\n"),
}


@pytest.mark.parametrize("way", HIDDEN)
def test_a_parameter_of_an_inner_function_hides_a_function_with_its_name(way):
    path, src = HIDDEN[way]
    g = Graph({path: src})
    rows = [e for e in g.linked.edges if e.kind == "calls" and g.name(e.dst_symbol).split(".")[-1].lower() == "count"]
    last = max(i for i, ln in enumerate(src.splitlines(), 1) if "ount(1)" in ln)
    assert [(e.line, e.provenance != "passed as a value", e.confidence >= 0.95) for e in rows] == [(last, True, True)]


# ---- second round of unfamiliar code -----------------------------------------------------------------
API = "from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/{id}')\ndef show(id): pass\n"
BASES = {
    "settings class": ("config.py", "class Settings(BaseSettings):\n    API: str = '/api/v1'\n\nsettings = Settings()\n", "from config import settings\n", "settings.API", ("/api/v1/{id}", 0.8)),
    "constant": ("config.py", "API = '/api/v1'\n", "from config import API\n", "API", ("/api/v1/{id}", 1.0)),
    "constant of a module": ("config.py", "API = '/api/v1'\n", "import config\n", "config.API", ("/api/v1/{id}", 1.0)),
    "environment with a default": ("config.py", "import os\nAPI = os.getenv('API', '/api/v1')\n", "from config import API\n", "API", ("/api/v1/{id}", 0.8)),
    "environment without one": ("config.py", "import os\nAPI = os.environ['API']\n", "from config import API\n", "API", ("/{id}", 0.6)),
    "a call": ("config.py", "def base(): return '/x'\n", "from config import base\n", "base()", ("/{id}", 0.6)),
}


@pytest.mark.parametrize("way", BASES)
def test_a_prefix_from_a_setting(way):
    path, config, use, expr, expected = BASES[way]
    g = Graph({path: config, "pets.py": API, "main.py": f"from fastapi import FastAPI\nimport pets\n{use}app = FastAPI()\napp.include_router(pets.router, prefix={expr})\n"})
    [e] = g.linked.endpoints
    assert (e.path, e.confidence) == expected and bool(e.note) == (e.confidence < 0.95)


def test_prefixes_from_settings_in_other_frameworks():
    g = Graph({"config.js": "const config = { base: '/api' };\nmodule.exports = config;\n", "app.js": "const config = require('./config');\nconst pets = require('./pets');\nconst app = express();\napp.use(config.base, pets);\n", "pets.js": ROUTER["pets.js"]})
    assert [(e.path, e.confidence) for e in g.linked.endpoints] in ([("/api/{id}", 1.0)], [("/{id}", 0.6)])
    g = Graph({"site/settings.py": "BASE = 'v1/'\n", "site/urls.py": "from django.conf import settings\nfrom django.urls import path, include\nurlpatterns = [path(settings.BASE, include('shop.urls'))]\n", "shop/__init__.py": "", "shop/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('x', views.x)]\n", "shop/views.py": "def x(r): pass\n"})
    assert [(e.path, e.confidence) for e in g.linked.endpoints] == [("/v1/x", 1.0)]
    g = Graph({"main.ts": "async function boot() { const app = await NestFactory.create(M); app.setGlobalPrefix(process.env.PREFIX); }\n", "cats.ts": "@Controller('cats')\nexport class Cats {\n  @Get()\n  all() {}\n}\n"})
    assert [e.confidence for e in g.linked.endpoints] == [0.6]


C_FILES = {"pet.h": "#pragma once\nint feed(int amount);\nint missing(void);\n", "main.c": "#include \"pet.h\"\nint main(void) { feed(1); return missing(); }\n"}


def test_a_call_through_a_header_reaches_the_body():
    g = Graph(C_FILES | {"pet.c": "#include \"pet.h\"\nint feed(int amount) { return amount; }\n"})
    assert g.to("main") == {"pet.c:feed": 0.95, "pet.h:missing": 0.95}
    g = Graph(C_FILES | {"pet.c": "int feed(int amount) { return amount; }\n", "mock.c": "int feed(int amount) { return 0; }\n", "own.c": "static int feed(int amount) { return 1; }\n"})
    assert "pet.h:feed" in g.to("main"), "two bodies: only the promise is certain"


CPP = {"include/pet.h": "#pragma once\nclass ZOO_EXPORT Pet {\n public:\n  Pet() = default;\n  virtual void feed(int amount);\n  int age() const;\n};\nZOO_API int count_pets();\n", "src/pet.cpp": "#include \"pet.h\"\nvoid Pet::feed(int amount) {}\nint Pet::age() const { return 1; }\nint count_pets() { return 0; }\n",
       "src/cat.h": "#include \"pet.h\"\nclass ZOO_EXPORT Cat : public Pet {\n public:\n  void feed(int amount) override;\n};\n", "src/main.cpp": "#include \"pet.h\"\n#include \"cat.h\"\nint main() {\n  Pet pet;\n  pet.feed(1);\n  return pet.age() + count_pets();\n}\n"}


def test_export_macros_do_not_hide_a_class():
    g = Graph(CPP)
    assert [(g.name(e.src_symbol), g.name(e.dst_symbol)) for e in g.linked.edges if e.kind == "inherits"] == [("Cat", "Pet")]
    assert not [e for e in g.linked.edges if e.label == "calls itself"]
    assert {k for k in g.to("main") if "cat.h" not in k} == {"src/pet.cpp:Pet.feed", "src/pet.cpp:Pet.age", "src/pet.cpp:count_pets"}


def test_php_names_mean_their_own_namespace():
    g = Graph({"app/Request.php": "<?php\nnamespace App\\Http;\nclass Request { function all() {} }\n", "lib/Request.php": "<?php\nnamespace Lib;\nclass Request {}\n", "app/PetRequest.php": "<?php\nnamespace App\\Http;\nclass PetRequest extends Request { function go() { $this->all(); } }\n",
               "app/Other.php": "<?php\nnamespace App\\Other;\nclass Far extends Request {}\nclass Full extends \\Lib\\Request {}\n"})
    assert {(g.name(e.src_symbol), e.dst_file, e.confidence >= 0.95) for e in g.linked.edges if e.kind == "inherits"} == {("PetRequest", "app/Request.php", True), ("Full", "lib/Request.php", True)}
    assert set(g.to("PetRequest.go")) == {"app/Request.php:Request.all"}


def test_php_helpers_and_self():
    from codescope.intel.linking import link
    g = Graph({"src/helpers.php": "<?php\nfunction money($x) {}\n", "src/other.php": "<?php\nfunction rare_thing() {}\n", "src/Pet.php": "<?php\nnamespace App;\nclass Pet {\n  static function make() { self::check(); return new self(1); }\n  static function late() { return new static(2); }\n  static function check() { money(1); rare_thing(); }\n}\n"})
    linked = link(g.files, {"composer.json": '{"autoload": {"files": ["src/helpers.php"]}}'})
    rows = {(g.name(e.src_symbol), g.name(e.dst_symbol)): (e.confidence, e.label) for e in linked.edges if e.kind == "calls"}
    assert rows == {("Pet.make", "Pet.check"): (1.0, ""), ("Pet.make", "Pet"): (1.0, "creates"), ("Pet.late", "Pet"): (0.95, "creates"), ("Pet.check", "money"): (0.95, ""), ("Pet.check", "rare_thing"): (0.7, "")}


def test_a_constant_that_holds_a_function_can_be_called():
    g = Graph({"ui.ts": "export const petVariants = cva('a', {});\nexport const useStore = create<State>()((set) => ({}));\nexport const limit = 5;\nexport const list = [1];\n", "use.tsx": "import { petVariants, useStore, limit } from './ui';\nexport function Go() { petVariants({ size: 1 }); useStore((s) => s.x); return limit; }\n"})
    assert g.to("Go") == {"ui.ts:petVariants": 1.0, "ui.ts:useStore": 1.0}


def test_go_functions_with_several_results():
    g = Graph({"a.go": "package a\n\ntype Ctx struct{}\nfunc (c *Ctx) Value(k any) {}\n\nfunc Make(w int) (c *Ctx, err error) { return nil, nil }\n\nfunc use() {\n\tc, _ := Make(1)\n\tc.Value(2)\n}\n"})
    assert g.to("use") == {"a.go:Make": 1.0, "a.go:Ctx.Value": 0.95}


# ---- what could not be resolved, and in which order methods are looked for ---------------------------
def test_calls_without_a_target_are_counted_with_their_cause():
    g = Graph({"store.py": "import requests\n\nclass Store:\n    def save(self): pass\n    def drop(self): pass\n\nclass Other:\n    def save(self): pass\n",
               "use.py": "import requests\nfrom store import Store\n\ndef go(x, save):\n    x.save()\n    x.save()\n    x.child.save()\n    requests.save()\n    save()\n    x.nowhere()\n    Store().missing()\n\ndef far(x):\n    getattr(x, NAME)()\n    x.save()\n"})
    assert g.linked.unknown["save"] == {"receiver type unknown": {"count": 4, "examples": [{"path": "use.py", "line": n} for n in (5, 6, 7, 15)]}, "a function that was handed in": {"count": 1, "examples": [{"path": "use.py", "line": 9}]}}
    assert g.linked.outside == {"save": 1} and "nowhere" not in g.linked.unknown
    assert g.linked.unknown[""]["name chosen while running"]["count"] == 1


DIAMONDS = {
    "python": ("a.py", "class A:\n    def who(self): pass\nclass B(A): pass\nclass C(A):\n    def who(self): pass\nclass D(B, C):\n    def go(self): self.who()\n", "C.who"),
    "python, no valid order": ("a.py", "class A:\n    def who(self): pass\nclass B(A):\n    def who(self): pass\nclass D(A, B):\n    def go(self): self.who()\n", "A.who"),
    "ruby": ("a.rb", "module M\n  def who; end\nend\nmodule N\n  def who; end\nend\nclass Base\n  def who; end\nend\nclass D < Base\n  include M\n  include N\n  def go\n    self.who()\n  end\nend\n", "N.who"),
    "scala": ("A.scala", "class Base { def who() = 1 }\ntrait M { def who() = 2 }\ntrait N { def who() = 3 }\nclass D extends Base with M with N { def go() = this.who() }\n", "N.who"),
    "php": ("a.php", "<?php\ntrait T { function who() {} }\nclass Base { function who() {} }\nclass D extends Base { use T; function go() { $this->who(); } }\n", "T.who"),
    "java": ("A.java", "interface I { default void who() {} }\nclass Base { public void who() {} }\nclass D extends Base implements I { void go() { this.who(); } }\n", "Base.who"),
}


@pytest.mark.parametrize("way", DIAMONDS)
def test_the_method_that_runs_when_several_are_inherited(way):
    path, src, expected = DIAMONDS[way]
    got = Graph({path: src}).to("D.go")
    assert max(got, key=got.get) == f"{path}:{expected}"


def test_functions_stored_under_a_name():
    files = {"table.js": "import { sendMail } from './mail';\nexport const jobs = { deliverOrder: sendMail, close: sendMail };\n", "mail.js": "export function sendMail() {}\nexport function other() {}\n", "run.js": "function go(registry) { registry.deliverOrder(); registry.close(); }\n"}
    assert Graph(files).to("go") == {"mail.js:sendMail": 0.6}, "close is a name that everything uses"
    assert Graph(files | {"more.js": "import { other } from './mail';\nexport const more = { deliverOrder: other };\n"}).to("go") == {}, "two functions under one name say nothing"


def test_values_that_name_each_other_come_to_an_end():
    g = Graph({"a.go": "package a\n\nfunc use() {\n\tc, _ := c.Next()\n\td, _ := e.Make()\n\te, _ := d.Make()\n\tc.Deep()\n\td.Deep()\n}\n", "a.js": "const one = { goThere: two.goThere };\nconst two = { goThere: one.goThere };\nfunction go(x) { x.goThere(); }\n"})
    assert not [e for e in g.linked.edges if e.kind == "calls"]


# ---- every way of binding a name hides the outer one ---------------------------------------------------
BINDS = {
    "for": "    for total in xs:\n        print(total)\n", "for, several": "    for i, total in xs:\n        print(total)\n", "with": "    with open('x') as total:\n        print(total)\n", "except": "    try:\n        pass\n    except E as total:\n        print(total)\n",
    "walrus": "    if (total := xs):\n        print(total)\n", "match": "    match xs:\n        case total:\n            print(total)\n", "match, part": "    match xs:\n        case Point(x=total):\n            print(total)\n", "comprehension": "    return [print(total) for total in xs]\n",
    "generator": "    return sum(print(total) for total in xs)\n", "assignment": "    total = 1\n    print(total)\n", "assignment, then handed on by name": "    total = 1\n    print(value=total)\n",
}


@pytest.mark.parametrize("way", BINDS)
def test_python_bindings_hide_an_imported_function(way):
    g = Graph({"lib.py": "def total(): pass\n", "m.py": f"from lib import total\n\ndef go(xs):\n{BINDS[way]}\n\ndef plain():\n    print(total)\n"})
    assert g.to("go") == {} and g.to("plain") == {"lib.py:total": 0.8}


def test_python_names_that_stay_global():
    g = Graph({"lib.py": "def total(): pass\n", "m.py": "from lib import total\n\ndef go(xs):\n    global total\n    print(total)\n    total = 2\n", "top.py": "from lib import total\nfor total in [1]:\n    print(total)\n"})
    assert g.to("go") == {"lib.py:total": 0.8} and not [e for e in g.linked.edges if e.kind == "calls" and e.src_file == "top.py"]


@pytest.mark.parametrize("path,src", [
    ("a.js", "function total() {}\nfunction go(xs) { for (const total of xs) { use(total); } }\n"), ("b.js", "function total() {}\nfunction go(xs) { try { run(); } catch (total) { use(total); } }\n"), ("c.js", "function total() {}\nfunction go(xs) { const { total } = xs; use(total); }\n"),
    ("a.go", "package a\nfunc total() {}\nfunc run(xs []int) {\n\tfor _, total := range xs { use(total) }\n}\n"), ("b.go", "package a\nfunc total() {}\nfunc run(x any) {\n\tswitch total := x.(type) {\n\tcase int: use(total)\n\t}\n}\n"),
    ("a.rs", "fn total() {}\nfn go(x: Option<u8>) { match x { Some(total) => run(total), None => {} } }\n"), ("b.rs", "fn total() {}\nfn go(xs: Vec<u8>) { for total in xs { run(total); } }\n"),
    ("a.kt", "fun total() {}\nfun go(xs: List<Int>) { for (total in xs) { use(total) } }\n"), ("a.rb", "def total\nend\ndef go\n  run\nrescue Oops => total\n  use(total)\nend\n"),
])
def test_bindings_in_other_languages(path, src):
    g = Graph({path: src})
    assert not [e for e in g.linked.edges if e.kind == "calls" and g.name(e.dst_symbol) == "total"]


def test_an_index_of_a_compiler_takes_the_place_of_what_was_worked_out(monkeypatch):
    import sys
    import types
    from dataclasses import replace

    from codescope.intel.linking import link

    def merge(linker, index):  # noqa: ANN001, ANN202
        rows = [i for i, e in enumerate(linker.out.edges) if e.kind == "calls" and e.src_file in index]
        for i in rows:
            linker.out.edges[i] = replace(linker.out.edges[i], confidence=1.0, provenance="compiler index")
        return {linker.out.edges[i].src_file for i in rows}

    monkeypatch.setitem(sys.modules, "codescope.intel.scip_merge", types.SimpleNamespace(merge=merge))
    files = Graph({"a.rb": "def go(x)\n  x.settle_invoice\nend\n", "b.rb": "class Bill\n  def settle_invoice\n  end\nend\n"}).files
    plain = link(files)
    with_index = link(files, prior=plain.state, index={"a.rb"})
    assert with_index.changed == {"a.rb"} and [e.confidence for e in with_index.edges if e.kind == "calls"] == [1.0]
    assert link(files, prior=with_index.state, index={"a.rb"}).changed == set()
    back = link(files, prior=with_index.state)
    assert back.changed == {"a.rb"} and [e.confidence for e in back.edges if e.kind == "calls"] == [0.6]

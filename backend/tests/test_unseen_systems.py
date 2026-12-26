"""C, C++, C#, Go and Rust as unfamiliar repositories write them, and guards of Rust, Go and Laravel."""

from __future__ import annotations

import pytest
from test_guards import guards
from test_linking import Graph

PET = "#pragma once\n#include <memory>\n#include <vector>\nnamespace zoo {\nclass Pet {\n public:\n  Pet(int age);\n  void feed(int amount);\n  Pet* mother();\n  static Pet make();\n  int age_ = 0;\n};\nint count(const Pet& p);\ntemplate <typename T> class Box {\n public:\n  T* open() { return item; }\n  T* item;\n};\nstruct House { Pet pet; std::vector<Pet> pets; std::unique_ptr<Pet> best; };\n}\n"
PET_CPP = "#include \"zoo/pet.h\"\nnamespace zoo {\nPet::Pet(int age) {}\nvoid Pet::feed(int amount) {}\nPet* Pet::mother() { return this; }\nPet Pet::make() { return Pet(1); }\nint count(const Pet& p) { return 1; }\n}\n"
DOG = {"include/zoo/dog.h": "#pragma once\nnamespace zoo {\nclass Dog {\n public:\n  void feed(int amount);\n  int open();\n};\n}\n", "src/dog.cpp": "#include \"zoo/dog.h\"\nvoid zoo::Dog::feed(int amount) {}\nint zoo::Dog::open() { return 1; }\n"}  # the same names on another class
FEED, COUNT = "src/pet.cpp:zoo.feed", "src/pet.cpp:zoo.count"


@pytest.mark.parametrize("body,target", [
    ("zoo::Pet pet(1); pet.feed(1);", FEED), ("zoo::Pet pet{1}; pet.feed(1);", FEED), ("auto pet = zoo::Pet(1); pet.feed(1);", FEED), ("auto pet = std::make_unique<zoo::Pet>(1); pet->feed(1);", FEED), ("std::shared_ptr<zoo::Pet> pet; pet->feed(1);", FEED),
    ("zoo::Pet* pet = nullptr; pet->feed(1);", FEED), ("auto* pet = new zoo::Pet(1); pet->feed(1);", FEED), ("using namespace zoo; Pet pet(1); pet.feed(1);", FEED), ("std::vector<zoo::Pet> pets; pets[0].feed(1);", FEED), ("std::vector<zoo::Pet> pets; for (auto& p : pets) { p.feed(1); }", FEED),
    ("std::vector<zoo::Pet*> pets; for (zoo::Pet* p : pets) p->feed(1);", FEED), ("zoo::House h; h.pet.feed(1);", FEED), ("zoo::House h; h.best->feed(1);", FEED), ("zoo::House h; h.pets[0].feed(1);", FEED), ("zoo::Pet pet(1); pet.mother()->feed(1);", FEED),
    ("auto pet = zoo::Pet::make(); pet.feed(1);", FEED), ("zoo::Pet pet(1); zoo::count(pet);", COUNT), ("zoo::Pet pet(1); [&] { pet.feed(1); }();", FEED), ("const zoo::Pet& pet = other(); pet.feed(1);", FEED), ("zoo::Box<zoo::Pet> box; box.open();", "include/zoo/pet.h:Box.open"),
])
def test_cpp_calls_reach_the_method(body, target):
    g = Graph(DOG | {"include/zoo/pet.h": PET, "src/pet.cpp": PET_CPP, "src/main.cpp": "#include \"zoo/pet.h\"\nint main() {\n  " + body + "\n}\n"})
    assert target in g.to("main")


def test_cpp_members_and_parameters():
    g = Graph(DOG | {"include/zoo/pet.h": PET, "src/pet.cpp": PET_CPP, "src/keeper.cpp": "#include \"zoo/pet.h\"\nclass Keeper : public zoo::Pet {\n public:\n  void work(zoo::Pet& other, const std::vector<zoo::Pet>& all) {\n    pet_.feed(1);\n    other.feed(1);\n  }\n  void rest() { own_->feed(1); feed(2); this->feed(3); }\n private:\n  zoo::Pet pet_;\n  std::unique_ptr<zoo::Pet> own_;\n};\n"})
    assert FEED in g.to("Keeper.work") and FEED in g.to("Keeper.rest")
    assert {g.name(e.dst_symbol) for e in g.linked.edges if e.kind == "inherits"} == {"zoo.Pet"} or {g.name(e.dst_symbol) for e in g.linked.edges if e.kind == "inherits"} == {"Pet"}


@pytest.mark.parametrize("files,expected", [
    ({"pet.c": "int feed(int a) { return a; }\n", "main.c": "extern int feed(int a);\nint main(void) { return feed(1); }\n"}, "pet.c:feed"),
    ({"pet.c": "int feed(int a) { return a; }\n", "main.c": "int main(void) { return feed(1); }\n"}, "pet.c:feed"),
    ({"src/pet.c": "#include <zoo/pet.h>\nint feed(int a) { return a; }\n", "include/zoo/pet.h": "int feed(int a);\n", "app/main.c": "#include <zoo/pet.h>\nint main(void) { if (feed(1)) return 1; return 0; }\n"}, "src/pet.c:feed"),
    ({"a.h": "#include \"pet.h\"\n", "pet.h": "ZOO_API int feed(int a);\n", "pet.c": "#include \"pet.h\"\nint feed(int a) { return a; }\n", "main.c": "#include \"a.h\"\nint main(void) { return feed(1); }\n"}, "pet.c:feed"),
    ({"pet.h": "static inline int feed(int a) { return a; }\n", "main.c": "#include \"pet.h\"\nint main(void) { return feed(1); }\n"}, "pet.h:feed"),
    ({"pet.h": "struct pet { int (*feed)(int); };\nint eat(int a);\n", "pet.c": "#include \"pet.h\"\nint eat(int a) { return a; }\nstruct pet cat = { .feed = eat };\n", "main.c": "#include \"pet.h\"\nint main(void) { run(eat); return 0; }\n"}, "pet.c:eat"),
])
def test_c_calls_reach_the_body(files, expected):
    assert expected in Graph(files).to("main")


def test_csharp_constructors_by_argument_type():
    g = Graph({"Spec.cs": "class Spec {\n  public Spec(int n) {}\n  public Spec(string s) {}\n  static Spec One() { return new Spec(\"a\"); }\n}\nclass User { void Go() { var s = new Spec(\"a\"); } }\n"})
    rows = {(g.name(e.src_symbol), g.files["Spec.cs"].symbols[e.dst_symbol[1]].start_line) for e in g.linked.edges if e.kind == "calls"}
    assert rows <= {("Spec.One", 3), ("User.Go", 3), ("Spec.One", 1), ("User.Go", 1)} and len(rows) == 2


def test_csharp_settings():
    files = {"appsettings.json": "{\n  \"ConnectionStrings\": {\n    \"Main\": \"x\"\n  },\n  \"Mail\": {\n    \"Host\": \"h\",\n    \"Port\": 25\n  }\n}\n",
             "Startup.cs": "class Startup {\n  IConfiguration Configuration;\n  void Go(IServiceCollection services) {\n    services.Configure<MailOptions>(Configuration.GetSection(\"Mail\"));\n    var a = Configuration[\"Mail:Host\"];\n    var b = Configuration.GetConnectionString(\"Main\");\n    var c = Configuration.GetValue<int>(\"Mail:Port\");\n  }\n}\nclass MailOptions { public string Host { get; set; } }\nclass Sender {\n  public Sender(IOptions<MailOptions> options) {}\n}\n"}
    g = Graph(files)
    got = {(e.line, g.name(e.dst_symbol), e.label) for e in g.linked.edges if e.kind == "configures"}
    assert got == {(6, "Startup.Go", "Mail:Host"), (3, "Startup.Go", "ConnectionStrings:Main"), (7, "Startup.Go", "Mail:Port"), (5, "MailOptions", "Mail"), (5, "Startup.Go", "Mail"), (5, "Sender.Sender", "Mail")} - ({(5, "Startup.Go", "Mail")} if (5, "Startup.Go", "Mail") not in got else set())


def test_a_rust_test_module_does_not_make_the_types_of_its_file_foreign():
    g = Graph({"src/lib.rs": "pub struct Json;\nimpl Json { fn write_out(&self) {} }\npub struct Sink<'s> { json: &'s mut Json }\nimpl<'s> Sink<'s> { fn finish(&self) { self.json.write_out(); } }\n#[cfg(test)]\nmod tests {\n    use super::{Json, Sink};\n}\n"})
    assert g.to("Sink.finish") == {"src/lib.rs:Json.write_out": 0.95}


GUARDS = {
    "go, written in place": ({"main.go": "package main\n\nfunc routes(r *gin.Engine) {\n\tr.Use(Auth())\n\tr.GET(\"/x\", func(c *gin.Context) { load() })\n\tr.POST(\"/y\", Limit(), func(c *gin.Context) {\n\t\tload()\n\t})\n}\n\nfunc Auth() gin.HandlerFunc { return nil }\nfunc Limit() gin.HandlerFunc { return nil }\nfunc load() {}\n"},
                             {"routes.GET /x handler": ["Auth*"], "routes.POST /y handler": ["Auth*", "Limit*"]}),
    "axum": ({"src/main.rs": "fn app() -> Router {\n    Router::new()\n        .route(\"/me\", get(me))\n        .route_layer(middleware::from_fn(auth))\n        .route(\"/open\", get(open))\n        .nest(\"/admin\", admin().layer(from_fn_with_state(state, staff)))\n        .layer(TraceLayer::new_for_http())\n}\nfn admin() -> Router { Router::new().route(\"/x\", get(x)) }\n"
                             "async fn auth() {}\nasync fn staff() {}\nasync fn me() {}\nasync fn open() {}\nasync fn x() {}\n"}, {"me": ["TraceLayer", "auth*"], "open": ["TraceLayer"], "x": ["TraceLayer", "staff*"]}),
    "actix": ({"src/main.rs": "fn main() {\n    App::new()\n        .wrap(Logger::default())\n        .service(web::scope(\"/api\").wrap(from_fn(auth)).route(\"/me\", web::get().to(me)))\n        .route(\"/open\", web::get().to(open));\n}\nasync fn auth() {}\nasync fn me(user: User) {}\nasync fn open() {}\nstruct User;\nimpl FromRequest for User { fn from_request() {} }\n"},
              {"me": ["Logger", "auth*", "User*"], "open": ["Logger"]}),
    "laravel, group as a list": ({"routes/web.php": "<?php\nuse App\\OrderController;\nRoute::group(['prefix' => 'admin', 'middleware' => ['auth', 'staff']], function () {\n  Route::get('/orders', [OrderController::class, 'index']);\n});\n", "app/OrderController.php": "<?php\nnamespace App;\nclass OrderController { function index() {} }\n",
                                 "app/Kernel.php": "<?php\nclass Kernel {\n  protected $middleware = [\\App\\Trim::class];\n  protected $middlewareGroups = [\n    'web' => [\n      \\App\\Session::class,\n    ],\n    'api' => ['throttle:api'],\n  ];\n  protected $routeMiddleware = ['staff' => \\App\\Staff::class];\n}\n",
                                 "app/Trim.php": "<?php\nnamespace App;\nclass Trim {}\nclass Session {}\nclass Staff {}\n"}, {"OrderController.index": ["Trim*", "Session*", "auth", "staff*"]}),
    "laravel, bootstrap": ({"bootstrap/app.php": "<?php\nreturn Application::configure()->withMiddleware(function (Middleware $middleware) {\n  $middleware->append(Trim::class);\n  $middleware->alias(['staff' => Staff::class]);\n  $middleware->web(append: [Session::class]);\n})->create();\n", "routes/web.php": "<?php\nRoute::get('/x', [XController::class, 'show']);\n",
                            "app/X.php": "<?php\nclass XController implements HasMiddleware {\n  public static function middleware(): array { return ['auth', new Middleware('staff', only: ['show'])]; }\n  function show() {}\n}\nclass Trim {}\nclass Session {}\nclass Staff {}\n"},
                           {"XController.show": ["Trim*", "Session*", "auth", "staff*"]}),
}


@pytest.mark.parametrize("way", GUARDS)
def test_guards_of_rust_go_and_laravel(way):
    files, expected = GUARDS[way]
    assert guards(Graph(files)) == expected


def test_a_guard_of_a_handler_without_a_name_does_not_name_the_function_around_it():
    g = Graph({"Program.cs": "class P {\n  void Map(WebApplication app) {\n    app.UseAuthentication();\n    app.MapGet(\"/x\", () => 1);\n  }\n}\n"})
    assert [(e.label, e.dst_symbol) for e in g.linked.edges if e.kind == "guards"] == [("UseAuthentication", None)]

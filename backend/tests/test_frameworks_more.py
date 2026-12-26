"""Frameworks of Kotlin, Swift, Dart, Scala, Rust, C++, R and Lua: what must be found, and what only looks like it."""

from __future__ import annotations

import time

import pytest
from test_incremental import Project, result
from test_linking import Graph

from codescope.intel.frameworks_more import play_routes
from codescope.intel.languages import detect
from codescope.intel.linking import link
from codescope.intel.model import ParsedFile
from codescope.intel.parsing import parse_source


def routes(files: dict[str, str]) -> set[tuple[str, str, str, bool]]:
    """(method, address, handler, certain)"""
    g = Graph(files)
    return {(e.method, e.path, g.name(e.handler), not e.note) for e in g.linked.endpoints}


def edges(files: dict[str, str], kind: str) -> set[tuple[str, str, str]]:
    """(from, to, label)"""
    g = Graph(files)
    return {(g.name(e.src_symbol), g.name(e.dst_symbol), e.label) for e in g.linked.edges if e.kind == kind}


# ---- Kotlin ----------------------------------------------------------------------------------------
KTOR = {
    "src/App.kt": 'package shop\n\nimport io.ktor.server.routing.*\nimport shop.web.orders\n\nfun Application.module() {\n    val client = HttpClient()\n    routing {\n        get("/health") { call.respond(1) }\n        // get("/old") { }\n        route("/api") {\n            orders()\n            authenticate("jwt") {\n                post("/pay") { client.get("/far") { } }\n            }\n        }\n        get(PATHS.home) { }\n    }\n}\n',
    "src/web/Orders.kt": 'package shop.web\n\nimport io.ktor.server.routing.*\n\nfun Route.orders() {\n    route("/orders") {\n        get { }\n        get("/{id?}") { load() }\n        route("/x", HttpMethod.Put) { handle { } }\n    }\n}\n\nfun Route.lonely() {\n    get("/lonely") { }\n}\n\nfun load() {\n    cache.get("/no") { }\n    get("/no")\n}\n',
}


def test_ktor_routes_are_put_together_across_files():
    assert routes(KTOR) == {("GET", "/health", "module", True), ("POST", "/api/pay", "module", True), ("GET", "/{}", "module", False), ("GET", "/api/orders", "orders", True), ("GET", "/api/orders/{id}", "orders", True),
                            ("PUT", "/api/orders/x", "orders", True), ("GET", "/lonely", "lonely", False)}  # nobody mounts the last one


def test_exposed_tables():
    files = {"Tables.kt": 'object Customers : IntIdTable() {\n    val name = varchar("name", 50)\n}\nobject Orders : Table("orders") {\n    val customer = reference("customer_id", Customers)\n    // val old = reference("old_id", Notes)\n}\nobject Notes : Listing("notes")\n', "Store.kt": "class Store {\n    fun all() = Orders.selectAll()\n    fun add() { Orders.insert { } }\n}\n"}
    g = Graph(files)
    assert {s.name: s.meta.get("table") for s in g.files["Tables.kt"].symbols} == {"Customers": "Customers", "Orders": "orders", "Notes": None}
    assert edges(files, "relates") == {("Orders", "Customers", "Customers")} and edges(files, "queries") == {("Store.all", "Orders", "reads"), ("Store.add", "Orders", "writes")}


# ---- Swift -------------------------------------------------------------------------------------------
VAPOR = {
    "Sources/routes.swift": 'import Vapor\n\nfunc routes(_ app: Application) throws {\n    app.get("health") { req in "ok" }\n    let api = app.grouped("api", "v1")\n    let safe = api.grouped(UserAuthenticator())\n    safe.post("pay", use: pay)\n    api.group("users") { users in\n        users.get(":id", use: show)\n    }\n    try api.register(collection: OrderController())\n    noteRoutes(api)\n    app.get(Paths.home) { req in "x" }\n    // app.get("old") { req in "x" }\n    client.get("far")\n}\nfunc pay(req: Request) -> String { "x" }\nfunc show(req: Request) -> String { "x" }\n',
    "Sources/OrderController.swift": 'import Vapor\n\nstruct OrderController: RouteCollection {\n    func boot(routes: RoutesBuilder) throws {\n        let orders = routes.grouped("orders")\n        orders.get(use: index)\n        orders.on(.DELETE, ":id", use: remove)\n    }\n    func index(req: Request) -> String { "x" }\n    func remove(req: Request) -> String { "x" }\n}\nstruct LostController: RouteCollection {\n    func boot(routes: RoutesBuilder) throws {\n        routes.get("lost", use: index)\n    }\n    func index(req: Request) -> String { "x" }\n}\nfunc noteRoutes(_ routes: RoutesBuilder) {\n    routes.get("notes") { req in "x" }\n}\n',
}


def test_vapor_routes_are_put_together_across_files():
    assert routes(VAPOR) == {("GET", "/health", "routes", True), ("POST", "/api/v1/pay", "pay", True), ("GET", "/api/v1/users/{id}", "show", True), ("GET", "/api/v1/orders", "OrderController.index", True), ("DELETE", "/api/v1/orders/{id}", "OrderController.remove", True),
                             ("GET", "/{}", "routes", False), ("GET", "/lost", "LostController.index", False), ("GET", "/api/v1/notes", "noteRoutes", True)}


def test_fluent_models():
    files = {"Order.swift": 'final class Order: Model {\n    static let schema = "orders"\n    @ID(key: .id) var id: UUID?\n    @Field(key: "total_sum") var total: Int\n    @Parent(key: "customer_id") var customer: Customer\n}\nfinal class Customer: Model {\n    static let schema = "customers"\n    @Children(for: \\.$customer) var orders: [Order]\n}\nfinal class Plain {\n    let schema = "no"\n}\n'}
    assert edges(files, "relates") == {("Order", "Customer", "Customer"), ("Customer", "Order", "Order")}
    order = Graph(files).files["Order.swift"].symbols[0].meta
    assert order["table"] == "orders" and [f["name"] for f in order["fields"]] == ["id", "total_sum", "customer_id"]


def test_swiftui_views_render_views():
    files = {"List.swift": "struct OrderList: View {\n    var body: some View {\n        VStack {\n            OrderRow(order: Order(id: 1))\n            Text(\"OrderFooter()\")\n        }\n    }\n}\n", "Row.swift": "struct OrderRow: View {\n    let order: Order\n    var body: some View { Text(\"x\") }\n}\nstruct Order {\n    let id: Int\n}\nstruct OrderFooter: View {}\n"}
    assert edges(files, "renders") == {("OrderList", "OrderRow", "OrderRow")} and ("OrderList", "Order", "creates") in edges(files, "calls")


# ---- Dart ----------------------------------------------------------------------------------------------
def test_flutter_widgets_render_widgets():
    files = {"lib/page.dart": "import 'tile.dart';\n\nclass OrderPage extends StatefulWidget {\n  State<OrderPage> createState() => _OrderPageState();\n}\n\nclass _OrderPageState extends State<OrderPage> {\n  @override\n  Widget build(BuildContext context) {\n    return Column(children: [OrderTile(Order(1)), helper()]);\n  }\n}\n\nWidget helper() => OrderTile(Order(2));\n",
             "lib/tile.dart": "class OrderTile extends StatelessWidget {\n  final Order order;\n  const OrderTile(this.order);\n  Widget build(BuildContext context) => Text('OrderPage()');\n}\n\nclass Order {\n  final int id;\n  Order(this.id);\n}\n"}
    assert edges(files, "renders") == {("_OrderPageState.build", "OrderTile", "OrderTile"), ("helper", "OrderTile", "OrderTile")}
    assert not any(b.startswith("OrderTile") for _, b, _ in edges(files, "calls"))


SHELF = {
    "bin/server.dart": "import 'package:shelf_router/shelf_router.dart';\nimport '../lib/orders.dart';\n\nvoid main() {\n  final app = Router();\n  app.get('/health', health);\n  app.get('/$name/x', health);\n  app.mount('/api/', OrderApi().router);\n  // app.get('/old', health);\n  client.get('/far', headers);\n  serve(app, 'localhost', 80);\n}\n\nResponse health(Request r) => Response.ok('x');\n",
    "lib/orders.dart": "import 'package:shelf_router/shelf_router.dart';\n\nclass OrderApi {\n  Router get router {\n    final router = Router()..post('/orders', add);\n    router.get('/orders/<id|[0-9]+>', (Request r, String id) => Response.ok(id));\n    return router;\n  }\n\n  Response add(Request r) => Response.ok('x');\n}\n\nclass LostApi {\n  @Route.delete('/lost/<id>')\n  Response remove(Request r, String id) => Response.ok('x');\n}\n",
}


def test_shelf_routes_are_put_together_across_files():
    got = routes(SHELF)
    assert {(m, p, sure) for m, p, _, sure in got} == {("GET", "/health", True), ("GET", "/{}", False), ("POST", "/api/orders", True), ("GET", "/api/orders/{id}", True), ("DELETE", "/lost/{id}", False)}
    assert {h for _, _, h, _ in got} >= {"health", "OrderApi.add", "LostApi.remove"}


def test_go_router_pages_do_not_answer_requests():
    files = {"lib/router.dart": "import 'pages.dart';\n\nfinal router = GoRouter(routes: [\n  GoRoute(path: '/orders', builder: (c, s) => const OrdersPage(), routes: [\n    GoRoute(path: ':id', pageBuilder: (c, s) => MaterialPage(child: OrderPage())),\n    GoRoute(path: Paths.more, builder: (c, s) => OrdersPage()),\n  ]),\n  ShellRoute(routes: [GoRoute(path: '/home', builder: (c, s) { return HomePage(); })]),\n]);\nfinal parts = [GoRoute(path: 'part', builder: (c, s) => HomePage())];\n",
             "lib/pages.dart": "class OrdersPage extends StatelessWidget {}\nclass OrderPage extends StatelessWidget {}\nclass HomePage extends StatelessWidget {}\n", "lib/api.dart": "Future load() => http.get('/orders');\n"}
    assert routes(files) == {("GET", "/orders", "OrdersPage", True), ("GET", "/orders/{id}", "OrderPage", True), ("GET", "/orders/{}", "OrdersPage", False), ("GET", "/home", "HomePage", True), ("GET", "/part", "HomePage", False)}
    assert not edges(files, "requests")


# ---- Scala -----------------------------------------------------------------------------------------------
def test_http4s_routes_are_put_together_across_files():
    files = {"Orders.scala": 'package shop\n\nimport org.http4s._\n\nclass Orders(db: Db) {\n  val routes = HttpRoutes.of[IO] {\n    case GET -> Root / "orders" / LongVar(id) => Ok(id)\n    case req @ (POST | PUT) -> Root / "orders" :? Page(p) => Ok(p)\n    case GET -> Root / Names.x => Ok("GET -> Root")\n    // case GET -> Root / "old" => Ok()\n  }\n  def pick(x: Any) = x match { case Some(y) => y }\n}\nclass Lost {\n  val routes = HttpRoutes.of[IO] { case GET -> Root => Ok("x") }\n}\n',
             "Main.scala": 'package shop\n\nimport org.http4s.server.Router\n\nobject Main {\n  val health = HttpRoutes.of[IO] { case GET -> Root / "health" => Ok("x") }\n  val app = Router("/api" -> new Orders(db).routes, "/" -> health).orNotFound\n}\n'}
    assert {(m, p, sure) for m, p, _, sure in routes(files)} == {("GET", "/api/orders/{id}", True), ("POST", "/api/orders", True), ("PUT", "/api/orders", True), ("GET", "/api/{}", False), ("GET", "/health", True), ("GET", "/", False)}


def test_akka_and_pekko_directives():
    files = {"Orders.scala": 'package shop\n\nimport org.apache.pekko.http.scaladsl.server.Directives._\n\nclass Orders {\n  val routes = pathPrefix("orders") {\n    concat(\n      pathEnd { get { complete("x") } ~ post { complete("y") } },\n      path(LongNumber / "lines") { id => get { complete("path(\\"no\\")") } },\n      (delete & path("all")) { complete("z") },\n      path(names.odd) { get { complete("z") } }\n    )\n  }\n  // path("old") { get { complete("x") } }\n}\n',
             "Main.scala": 'package shop\n\nimport org.apache.pekko.http.scaladsl.Http\n\nobject Main {\n  val route = pathPrefix("api") { new Orders().routes }\n  val health = path("health") { get { complete("x") } }\n  Http().newServerAt("localhost", 80).bind(route)\n  val cache = path("x")\n}\n'}
    assert {(m, p, sure) for m, p, _, sure in routes(files)} == {("GET", "/api/orders", True), ("POST", "/api/orders", True), ("GET", "/api/orders/{number}/lines", True), ("DELETE", "/api/orders/all", True), ("GET", "/api/orders/{}", False), ("GET", "/health", False)}


def test_play_routes_reach_their_controllers():
    code = "package controllers\n\nclass OrderController {\n  def show(id: Long) = 1\n  def add() = 2\n}\n"
    files = {"app/OrderController.scala": parse_source("scala", code.encode()), "conf/routes": ParsedFile("text"), "conf/admin.routes": ParsedFile("text")}
    play_routes(files["conf/routes"], "# GET /old controllers.OrderController.show\nGET   /orders/:id    controllers.OrderController.show(id: Long)\nPOST  /orders   controllers.OrderController.add()\n->  /admin  admin.Routes\nGET /files/*file controllers.Assets.at(path=\"/public\", file)\n")
    play_routes(files["conf/admin.routes"], "GET /users controllers.OrderController.add\n", whole=False)
    linked = link(files)
    name = lambda ref: ref and files[ref[0]].symbols[ref[1]].name  # noqa: E731
    assert [(e.method, e.path, name(e.handler), bool(e.note)) for e in linked.endpoints] == [("GET", "/orders/{id}", "show", False), ("POST", "/orders", "add", False), ("GET", "/files/{file}", None, False), ("GET", "/users", "add", True)]


# ---- Rust -------------------------------------------------------------------------------------------------
def test_diesel_and_sqlx_queries():
    files = {"src/schema.rs": "diesel::table! {\n    orders (id) {\n        id -> Int4,\n        customer_id -> Nullable<Int4>,\n    }\n}\n\ndiesel::table! {\n    customers (id) {\n        id -> Int4,\n    }\n}\n\n// diesel::table! { old (id) { id -> Int4, } }\ndiesel::joinable!(orders -> customers (customer_id));\n",
             "src/store.rs": "use crate::schema::*;\n\n#[derive(Queryable)]\n#[diesel(table_name = orders)]\npub struct Order {\n    id: i32,\n}\n\npub fn all(c: &mut C) -> Vec<Order> {\n    orders::table.load(c)\n}\n\npub fn add(c: &mut C) {\n    // customers::table.load(c)\n    diesel::insert_into(orders::table).values(1).execute(c);\n}\n",
             "db/notes.sql": "CREATE TABLE notes (id int);\n", "src/raw.rs": "pub async fn notes(p: &Pool) {\n    sqlx::query!(\"SELECT id FROM notes WHERE id = $1\", 1).fetch_all(p).await;\n}\n"}
    assert edges(files, "queries") == {("all", "orders", "reads"), ("add", "orders", "writes"), ("notes", "notes", "reads")}
    assert edges(files, "relates") == {("orders", "customers", "customers")} and ("Order", "orders", "stored in") in edges(files, "references")


# ---- C++ -----------------------------------------------------------------------------------------------------
def test_google_test_and_catch_cases_test_the_code():
    files = {"src/cart.cpp": "int add(int a) { return a; }\nint pay(int a) { return a; }\nint spare(int a) { return a; }\n", "src/cart.h": "int add(int a);\nint pay(int a);\nint spare(int a);\n",
             "tests/cart_test.cpp": '#include "../src/cart.h"\nTEST(Cart, Adds) {\n  EXPECT_EQ(add(1), 1);\n  // spare(1);\n}\nTEST(Cart, Pays) { pay(1); }\n', "tests/catch_test.cpp": '#include "../src/cart.h"\nTEST_CASE("adds twice", "[cart]") {\n  REQUIRE(add(2) == 2);\n}\nstatic int help() { return 1; }\n'}
    assert edges(files, "tests") == {("Cart.Adds", "add", "direct"), ("Cart.Pays", "pay", "direct"), ("adds twice", "add", "direct")}


def test_qt_slots_handle_signals():
    files = {"cart.h": "class Button : public QObject {\n  Q_OBJECT\n public:\n  Button();\n signals:\n  void clicked();\n};\nclass Cart : public QObject {\n public:\n  Cart(Button* b);\n  void add();\n  void clear();\n  void reset();\n};\nclass Other { public: void add(); };\n",
             "cart.cpp": '#include "cart.h"\nCart::Cart(Button* b) {\n  connect(b, &Button::clicked, this, &Cart::add);\n  connect(t, &QTimer::timeout, this, [this] { clear(); });\n  connect(b, SIGNAL(clicked()), this, SLOT(reset()));\n  // connect(b, &Button::clicked, this, &Cart::clear);\n  db.connect(host, port, name);\n}\nvoid Cart::add() {}\nvoid Cart::clear() {}\nvoid Cart::reset() {}\n'}
    assert edges(files, "handles") == {("Cart.add", "Button.clicked", "Button::clicked"), ("Cart.Cart", "", "QTimer::timeout"), ("Cart.reset", "", "clicked")}


def test_crow_and_drogon_routes():
    files = {"main.cpp": 'int main() {\n  crow::SimpleApp app;\n  crow::Blueprint bp("shop");\n  CROW_ROUTE(app, "/orders/<int>").methods("POST"_method, "PUT"_method)([](int id) { return add(id); });\n  CROW_ROUTE(app, "/health")([] { return 1; });\n  CROW_BP_ROUTE(bp, "/x")([] { return 1; });\n  CROW_ROUTE(app, PATH)([] { return 1; });\n  // CROW_ROUTE(app, "/old")([] { return 1; });\n}\n',
             "OrderCtrl.h": 'class OrderCtrl : public drogon::HttpController<OrderCtrl> {\n public:\n  METHOD_LIST_BEGIN\n  ADD_METHOD_TO(OrderCtrl::show, "/api/orders/{1:id}", Get, "LoginFilter");\n  METHOD_ADD(OrderCtrl::list, "/all", Get);\n  METHOD_LIST_END\n  void show(int id);\n  void list();\n};\n'}
    assert {(m, p, sure) for m, p, _, sure in routes(files)} == {("POST", "/orders/{int}", True), ("PUT", "/orders/{int}", True), ("GET", "/health", True), ("GET", "/shop/x", True), ("GET", "/{}", False), ("GET", "/api/orders/{id}", True), ("GET", "/all", False)}


# ---- R, Lua and scripts -------------------------------------------------------------------------------------------
def test_plumber_routes():
    files = {"api.R": "#* Lists orders\n#* @get /orders/<id:int>\n#* @serializer json\nshow <- function(id) {\n  load(id)\n}\n\n#* @post /orders\n#* @put /orders\nfunction(req) {\n  1\n}\n# @get /old\nplain <- function() 1\n", "run.R": "pr() %>% pr_get(\"/health\", check) %>% pr_run()\ncheck <- function() 1\n"}
    assert routes(files) == {("GET", "/orders/{id}", "show", True), ("POST", "/orders", "", True), ("PUT", "/orders", "", True), ("GET", "/health", "check", True)}


def test_shiny_controls_and_outputs():
    files = {"shop/ui.R": 'ui <- fluidPage(sliderInput("n", "N", 1, 2), plotOutput("plot"), plotOutput("gone"))\n', "shop/server.R": "server <- function(input, output) {\n  output$plot <- renderPlot({\n    hist(input$n)\n    # input$m\n    input$far\n  })\n}\n", "other/app.R": 'numericInput("far", "F", 1)\ntextInput("n", "N")\noutput$t <- renderText({ input$n })\n'}
    g = Graph(files)
    got = {(f"{e.src_file}:{e.line}", f"{e.dst_file}:{g.files[e.dst_file].symbols[e.dst_symbol[1]].name}", e.label) for e in g.linked.edges if e.kind == "references"}
    assert got == {("shop/ui.R:1", "shop/server.R:output$plot", "shows"), ("shop/server.R:3", "shop/ui.R:input$n", "reads"), ("other/app.R:3", "other/app.R:input$n", "reads")}


def test_lapis_routes():
    files = {"app.lua": 'local lapis = require("lapis")\nlocal app = lapis.Application()\napp:get("order", "/orders/:id", function(self)\n  return show(self)\nend)\napp:match("/pay", respond_to({\n  GET = function(self) end,\n  POST = function(self) end\n}))\napp:post(PATH, save)\n-- app:get("/old", save)\ncache:get("/no", save)\nfunction save(self) end\nreturn app\n', "plain.lua": 'app:get("/no", function() end)\n'}
    assert {(m, p, sure) for m, p, _, sure in routes(files)} == {("GET", "/orders/{id}", True), ("GET", "/pay", True), ("POST", "/pay", True), ("POST", "/{}", False)}


def test_scripts_that_load_scripts():
    files = {"a.sh": "source ./lib.sh\nbuild\n", "lib.sh": "build() { echo 1; }\n", "far.sh": "clean() { echo 1; }\n", "b.sh": "clean\n", "m.psm1": "function Get-One { 1 }\nfunction Get-Two { Get-One }\nExport-ModuleMember -Function Get-Two\n", "m.ps1": ". $PSScriptRoot/m.psm1\nImport-Module ./m.psm1\nGet-Two\n"}
    g = Graph(files)
    assert ("a.sh", "lib.sh") in {(e.src_file, e.dst_file) for e in g.linked.edges if e.kind == "calls" and e.confidence >= 0.95}
    assert [(s.name, s.exported) for s in g.files["m.psm1"].symbols] == [("Get-One", False), ("Get-Two", True)]
    assert all(e.confidence < 0.95 for e in g.linked.edges if e.src_file == "b.sh")


# ---- updates and hostile input ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("files,path,old,new", [
    (KTOR, "src/App.kt", 'route("/api")', 'route("/v2")'), (VAPOR, "Sources/routes.swift", '"api", "v1"', '"v2"'), (SHELF, "bin/server.dart", "/api/", "/v2/"),
    ({"a.swift": "struct A: View {\n    var body: some View { B(x: 1) }\n}\n", "b.swift": "struct B: View {\n    let x: Int\n}\n"}, "b.swift", ": View", ""),
])
def test_an_update_gives_the_same_as_a_fresh_import(files, path, old, new):
    project = Project({p: s.encode() for p, s in files.items()})
    first = project.link()
    before = first.by_file()
    project.put(path, files[path].replace(old, new))
    again, full = project.link(first.state), project.link()
    rows = full.by_file()
    assert result(again) == result(full) and result(again) != result(first)
    assert again.changed == {p for p in rows.keys() | before.keys() if rows.get(p) != before.get(p)}
    project.put(path, files[path])
    back = project.link(again.state)
    assert result(back) == result(first) and back.changed == again.changed


HOSTILE = {
    "a.kt": "import io.ktor\nfun Route.a() {\n" + 'route("/a") {\n' * 400 + 'get("/x") { }\n' + "}\n" * 401, "b.kt": 'object A : Table("a") {\n' + "val a = b(" * 8000 + "\n}\n", "a.swift": "import Vapor\nfunc r(app: Application) {\n" + 'app.grouped("a")' * 1 + '.grouped("a")' * 300 + '.get("x") { r in 1 }\n}\n',
    "a.dart": "// shelf\nfinal a = Router()" + "..get('/a', h)" * 4000 + ";\n", "b.dart": "final r = [" + "GoRoute(path: 'a', routes: [" * 150 + "])" * 150 + "];\n", "a.scala": 'import org.http4s\nval a = x match { case GET -> Root' + ' / "a"' * 3000 + " => 1 }\n",
    "b.scala": "import akka.http\nval r = " + 'pathPrefix("a") {\n' * 200 + "get { 1 }" + "}\n" * 200, "a.rs": "diesel::table! {" * 5000, "b.rs": "diesel::table! { a (id) {" + "a -> " * 20_000 + "}}", "a.cpp": 'CROW_ROUTE(app, "/a")' * 5000 + "connect(" * 300 + "&", "b.cpp": 'TEST_CASE("a") { a(); }\n' * 1500,
    "a.R": "#* @get /a\n" * 5000 + "function() 1\n", "b.R": 'textInput("a")\ninput$a\n' * 3000, "a.lua": 'local app = lapis.Application()\napp:match("/a", respond_to({' + "A = " * 9000 + "}))\n",
}


@pytest.mark.parametrize("path", HOSTILE)
def test_hostile_files_take_no_time(path):
    data = HOSTILE[path].encode()
    begun = time.perf_counter()
    pf = parse_source(detect(path, data).id, data)
    assert not pf.note.startswith("Parser failed"), pf.note
    link({path: pf})
    assert time.perf_counter() - begun < 8

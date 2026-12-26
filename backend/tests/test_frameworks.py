"""Routes, containers, stored data, queues and entry points, as each framework writes them."""

from __future__ import annotations

import pytest
from test_linking import Graph

from codescope.intel.linking import link
from codescope.intel.overview import build_overview
from codescope.intel.parsing import parse_source


def routes(g: Graph) -> set[str]:
    return {f"{e.method} {e.path} {g.name(e.handler) or e.handler_name}" for e in g.linked.endpoints}


ROUTES = {
    "flask blueprints": ({"app.py": "from flask import Flask\nfrom admin import bp, plain\nfrom api import api\napp = Flask(__name__)\napp.register_blueprint(bp, url_prefix='/staff')\napp.register_blueprint(plain)\napp.register_blueprint(api, url_prefix='/api')\ndef about(): pass\napp.add_url_rule('/about', view_func=about)\n",
                          "admin.py": "from flask import Blueprint\nbp = Blueprint('a', __name__, url_prefix='/admin')\nplain = Blueprint('p', __name__, url_prefix='/plain')\n\n@bp.route('/users/<int:id>', methods=['POST'])\ndef user(id): pass\n\n@plain.route('/x')\ndef x(): pass\n",
                          "api.py": "from flask import Blueprint\nfrom v1 import v1\napi = Blueprint('api', __name__)\napi.register_blueprint(v1, url_prefix='/v1')\n", "v1.py": "from flask import Blueprint\nv1 = Blueprint('v1', __name__)\n@v1.route('/ping')\ndef ping(): pass\n"},
                         {"POST /staff/users/{id} user", "GET /plain/x x", "GET /api/v1/ping ping", "GET /about about"}),
    "fastapi routers": ({"main.py": "from fastapi import FastAPI\nfrom api import router\napp = FastAPI()\napp.include_router(router, prefix='/v1')\n", "api.py": "from fastapi import APIRouter\nimport items\nrouter = APIRouter(prefix='/shop')\nrouter.include_router(items.router, prefix='/items')\n",
                         "items.py": "from fastapi import APIRouter\nrouter = APIRouter()\n@router.get('/{item_id:int}')\ndef one(item_id: int): pass\n"}, {"GET /v1/shop/items/{item_id} one"}),
    "django": ({"site/urls.py": "from django.urls import path, include, re_path\nfrom shop import views\nurlpatterns = [path('shop/', include('shop.urls')), re_path(r'^old/(?P<pk>\\d+)/$', views.old)]\n",
                "shop/__init__.py": "", "shop/urls.py": "from django.urls import path\nfrom . import views\nfrom rest_framework.routers import DefaultRouter\nrouter = DefaultRouter()\nrouter.register('orders', views.OrderViewSet)\nurlpatterns = [path('list/<int:page>', views.listing), path('detail', views.Detail.as_view(template_name='x'))]\n",
                "shop/views.py": "def listing(r, page): pass\ndef old(r, pk): pass\nclass Detail: pass\nclass OrderViewSet:\n    def list(self, r): pass\n"},
               {"ANY /shop/list/{page} listing", "ANY /shop/detail Detail", "ANY /old/{pk} old", "GET /shop/orders OrderViewSet.list", "POST /shop/orders views.OrderViewSet.create", "GET /shop/orders/{id} views.OrderViewSet.retrieve",
                "PUT /shop/orders/{id} views.OrderViewSet.update", "DELETE /shop/orders/{id} views.OrderViewSet.destroy"}),
    "express": ({"app.js": "const express = require('express');\nconst app = express();\nconst users = require('./routes/users');\napp.use('/api', auth, users);\napp.use('/shop', require('./routes/shop'));\napp.listen(3000);\n",
                 "routes/users.js": "const router = require('express').Router();\nconst nested = require('./nested');\nrouter.route('/users/:id').get(show).post(save);\nrouter.use('/deep', nested);\nfunction show(req, res) {}\nfunction save(req, res) {}\nmodule.exports = router;\n",
                 "routes/nested.js": "const router = require('express').Router();\nrouter.get('/x', x);\nfunction x() {}\nmodule.exports = router;\n", "routes/shop.js": "const router = require('express').Router();\nrouter.get('/', home);\nfunction home() {}\nmodule.exports = router;\n"},
                {"GET /api/users/{id} show", "POST /api/users/{id} save", "GET /api/deep/x x", "GET /shop home"}),
    "nestjs": ({"main.ts": "async function boot() { const app = await NestFactory.create(M); app.setGlobalPrefix('api'); }\n", "cats.controller.ts": "@Controller({ path: 'cats', version: '1' })\nexport class Cats {\n  @Get(':id')\n  one(@Param('id') id: string) {}\n  @Post()\n  add() {}\n}\n"},
               {"GET /api/cats/{id} Cats.one", "POST /api/cats Cats.add"}),
    "spring": ({"A.java": "@RestController\n@RequestMapping(value = \"/api\", produces = \"application/json\")\nclass A {\n  @GetMapping({\"/a\", \"/b\"})\n  void many() {}\n  @PostMapping(produces = \"text/plain\")\n  void plain() {}\n  @RequestMapping(path = \"/c\", method = RequestMethod.PUT)\n  void put() {}\n}\n"},
               {"GET /api/a A.many", "GET /api/b A.many", "POST /api A.plain", "PUT /api/c A.put"}),
    "laravel": ({"routes/web.php": "<?php\nuse App\\OrderController;\nRoute::prefix('admin')->middleware('auth')->group(function () {\n  Route::get('/orders', [OrderController::class, 'index']);\n  Route::controller(OrderController::class)->group(function () {\n    Route::post('/pay', 'pay');\n  });\n});\nRoute::match(['get', 'post'], '/both', 'App\\OrderController@both');\n",
                 "routes/api.php": "<?php\nuse App\\OrderController;\nRoute::apiResource('orders', OrderController::class)->only(['index', 'show']);\n", "app/OrderController.php": "<?php\nnamespace App;\nclass OrderController {\n  function index() {}\n  function show($id) {}\n  function pay() {}\n  function both() {}\n}\n"},
                {"GET /admin/orders OrderController.index", "POST /admin/pay OrderController.pay", "GET /both OrderController.both", "POST /both OrderController.both", "GET /api/orders OrderController.index", "GET /api/orders/{order} OrderController.show"}),
    "rails": ({"config/routes.rb": "Rails.application.routes.draw do\n  root 'home#index'\n  namespace :admin do\n    resources :orders, only: [:index, :show] do\n      member do\n        post :refund\n      end\n      resources :lines, only: :index\n    end\n  end\n  get '/about', to: 'home#about'\nend\n",
               "app/controllers/admin/orders_controller.rb": "class Admin::OrdersController\n  def index; end\n  def show; end\n  def refund; end\nend\n", "app/controllers/home_controller.rb": "class HomeController\n  def index; end\n  def about; end\nend\n"},
              {"GET / HomeController.index", "GET /admin/orders", "GET /admin/orders/{id}", "POST /admin/orders/{id}/refund", "GET /admin/orders/{order_id}/lines", "GET /about HomeController.about"}),
    "gin": ({"main.go": "package main\n\nfunc main() {\n\tr := gin.Default()\n\tv1 := r.Group(\"/v1\")\n\tadmin := v1.Group(\"/admin\")\n\tadmin.GET(\"/users/:id\", show)\n\tr.Handle(\"POST\", \"/raw\", raw)\n\tregister(v1)\n}\n\nfunc register(rg *gin.RouterGroup) {\n\trg.DELETE(\"/thing\", drop)\n}\n\nfunc show(c *gin.Context) {}\nfunc raw(c *gin.Context) {}\nfunc drop(c *gin.Context) {}\n"},
            {"GET /v1/admin/users/{id} show", "POST /raw raw", "DELETE /v1/thing drop"}),
    "chi and mux": ({"main.go": "package main\n\nfunc main() {\n\tr.Route(\"/api\", func(r chi.Router) {\n\t\tr.Get(\"/x\", x)\n\t})\n\ts := r.PathPrefix(\"/shop\").Subrouter()\n\ts.HandleFunc(\"/y\", y).Methods(\"POST\")\n\thttp.HandleFunc(\"GET /z\", z)\n}\nfunc x() {}\nfunc y() {}\nfunc z() {}\n"}, {"GET /api/x x", "POST /shop/y y", "GET /z z"}),
    "asp.net": ({"Program.cs": "var app = builder.Build();\nvar g = app.MapGroup(\"/api\");\nvar o = g.MapGroup(\"/orders\");\no.MapGet(\"/{id:int}\", Show);\nstatic void Show(int id) {}\n",
                 "OrdersController.cs": "[ApiController]\n[Route(\"api/[controller]\")]\npublic class OrdersController {\n  [HttpGet(\"{id}\")]\n  public void One(int id) {}\n  [HttpPost(\"/direct\")]\n  public void Direct() {}\n}\n"},
                {"GET /api/orders/{id} Show", "GET /api/Orders/{id} OrdersController.One", "POST /direct OrdersController.Direct"}),
    "next.js": ({"package.json": "{\"dependencies\": {\"next\": \"15\"}}", "app/(shop)/orders/[id]/page.tsx": "export default function Order() { return <p/>; }\n", "app/api/orders/route.ts": "export async function GET() {}\nexport const POST = async () => {};\n",
                 "pages/about/index.tsx": "export default function About() { return <p/>; }\n", "pages/_app.tsx": "export default function App() { return <p/>; }\n"},
                {"GET /orders/{id} Order", "GET /api/orders GET", "POST /api/orders POST", "GET /about About"}),
}


@pytest.mark.parametrize("framework", ROUTES)
def test_routes(framework):
    files, expected = ROUTES[framework]
    got = {r.removesuffix(" inline handler") for r in routes(Graph(files))}
    if framework == "rails":  # handlers of namespaced controllers may stay unresolved; the addresses must be right
        got, expected = {" ".join(r.split()[:2]) for r in got}, {" ".join(r.split()[:2]) for r in expected}
    assert got == expected


def test_a_handler_written_in_place_keeps_its_own_name():
    g = Graph({"app.js": "const router = express.Router();\nrouter.get('/:id', signedIn, function getOrder(req, res) { load(); });\nrouter.get('/', (req, res) => load());\nfunction load() {}\nfunction signedIn() {}\nfunction other() { getOrder(); }\n"})
    assert {(e.path, g.name(e.handler)) for e in g.linked.endpoints} == {("/{id}", "getOrder"), ("/", "GET / handler")}
    assert set(g.to("getOrder")) == {"app.js:load"} and g.to("other") == {}, "its name means nothing outside the route"


# ---- dependency injection ----------------------------------------------------------------------
def test_fastapi_depends():
    g = Graph({"m.py": "from fastapi import Depends, FastAPI\napp = FastAPI()\n\ndef session(): pass\n\n@app.get('/x')\ndef show(db=Depends(session)): pass\n"})
    assert g.to("show") == {"m.py:session": 0.85}, "the framework makes the call, and tests can replace what it supplies"


INJECTED = {
    "spring": {"A.java": "interface Orders { void find1(); }\nclass SqlOrders implements Orders { public void find1() {} }\n@Service\nclass Shop {\n  private final Orders orders;\n  Shop(Orders orders) { this.orders = orders; }\n  void go() { orders.find1(); }\n}\n"},
    "autowired": {"A.java": "interface Orders { void find1(); }\nclass SqlOrders implements Orders { public void find1() {} }\nclass Shop {\n  @Autowired\n  private Orders orders;\n  void go() { this.orders.find1(); }\n}\n"},
    "angular": {"a.ts": "interface Orders { find1(): void }\nclass SqlOrders implements Orders { find1() {} }\nclass Shop {\n  private orders = inject(Orders);\n  go() { this.orders.find1(); }\n}\n"},
    "nestjs": {"a.ts": "interface Orders { find1(): void }\nclass SqlOrders implements Orders { find1() {} }\nclass Shop {\n  constructor(private readonly orders: Orders) {}\n  go() { this.orders.find1(); }\n}\n"},
}


@pytest.mark.parametrize("way", INJECTED)
def test_an_injected_interface_leads_to_its_only_implementation(way):
    got = Graph(INJECTED[way]).to("Shop.go")
    assert {k.split(":")[1]: v for k, v in got.items()} == {"Orders.find1": 0.95, "SqlOrders.find1": 0.8}


def test_a_container_registration_picks_the_class():
    src = "interface IPay { void Go(); }\nclass Card : IPay { public void Go() {} }\nclass Cash : IPay { public void Go() {} }\nclass Shop {\n  private readonly IPay _pay;\n  public Shop(IPay pay) { _pay = pay; }\n  void Run() { _pay.Go(); }\n}\n"
    g = Graph({"A.cs": src, "Program.cs": "builder.Services.AddScoped<IPay, Cash>();\n"})
    assert g.to("Shop.Run") == {"A.cs:IPay.Go": 0.95, "A.cs:Cash.Go": 0.85}


# ---- stored data -------------------------------------------------------------------------------
STORED = {
    "django": ({"m.py": "class Order(models.Model):\n    total = models.IntegerField()\n\ndef go():\n    return Order.objects.filter(total=1)\n"}, "go"),
    "sqlalchemy": ({"m.py": "class Order(Base):\n    __tablename__ = 'orders'\n    id = Column(Integer)\n\ndef go(db):\n    return db.scalars(select(Order))\n"}, "go"),
    "prisma": ({"schema.prisma": "model Order {\n  id Int @id\n}\n", "a.ts": "export function go() { return prisma.order.findMany(); }\n"}, "go"),
    "spring data": ({"A.java": "@Entity\nclass Order {\n  private Long id;\n}\ninterface OrderRepo extends JpaRepository<Order, Long> {}\nclass Shop {\n  private final OrderRepo repo;\n  void go() { repo.findAll(); }\n}\n"}, "Shop.go"),
    "typeorm": ({"a.ts": "@Entity()\nclass Order { id: number }\nclass Shop {\n  constructor(private orders: Repository<Order>) {}\n  go() { return this.orders.find(); }\n}\n"}, "Shop.go"),
    "ef core": ({"A.cs": "class Order { public int Id; }\nclass Db : DbContext {\n  public DbSet<Order> Orders { get; set; }\n}\nclass Shop {\n  private Db _db;\n  void go() { _db.Orders.Where(1); }\n}\n"}, "Shop.go"),
    "active record": ({"a.rb": "class Order < ApplicationRecord\nend\ndef go\n  Order.where(id: 1)\nend\n"}, "go"),
    "eloquent": ({"a.php": "<?php\nclass Order extends Model {}\nfunction go() { return Order::where('id', 1); }\n"}, "go"),
}


@pytest.mark.parametrize("orm", STORED)
def test_queries_reach_the_stored_type(orm):
    files, caller = STORED[orm]
    got = Graph(files).to(caller, "queries")
    assert {k.split(":")[1] for k in got} == {"Order"} and all(v <= 0.95 for v in got.values())


def test_the_user_of_laravel_is_a_model():
    php = "<?php\nnamespace App\\Models;\nuse Illuminate\\Foundation\\Auth\\User as Authenticatable;\nclass User extends Authenticatable { }\nclass Other extends Thing { }\n"
    assert [s.name for s in parse_source("php", php.encode()).symbols if s.meta.get("model")] == ["User"]


JS_MODELS = {
    "mongoose": ("const Order = mongoose.model('Order', schema);\n", {"Order"}), "mongoose, reused": ("export const Order = mongoose.models.Order || mongoose.model('Order', schema);\n", {"Order"}),
    "mongoose, named import": ("const Order = model<IOrder>('Order', orderSchema);\n", {"Order"}), "sequelize": ("const Order = sequelize.define('Order', { id: 1 });\n", {"Order"}),
    "drizzle": ("export const orders = pgTable('orders', { id: serial('id') });\n", {"orders"}),
    "amd in one line": ("!function(){if(window.jQuery)var e=window.jQuery.fn.select2.amd;var n=1;e.define(\"select2/i18n/af\",[],function(){return{}}),e.define,e.require}();\n", set()),
    "umd wrapper": ("(function (root, factory) {\n  if (typeof define === 'function' && define.amd) { define('widget', ['jquery'], factory); }\n  else { root.widget = factory(root.jQuery); }\n}(this, function ($) { var a = $.define('widget', { x: 1 }); return a; }));\n", set()),
    "jquery plug-in": ("var plugin = $.fn.model('tabs', options);\nvar view = Backbone.model('Tab', {});\nvar x = customElements.define('my-tab', {});\n", set()),
    "machine learning": ("const net = tf.model('dense', layers);\n", set()),
}


@pytest.mark.parametrize("way", JS_MODELS)
def test_javascript_models_are_not_guessed(way):
    source, expected = JS_MODELS[way]
    assert {s.name for s in parse_source("javascript" if "<" not in source else "typescript", source.encode()).symbols if s.meta.get("model")} == expected


def test_code_of_another_project_takes_no_part():
    source = "from django.db import models\nfrom fastapi import FastAPI\nimport os\napp = FastAPI()\n\nclass Order(models.Model):\n    n = models.IntegerField()\n\n@app.get('/x')\ndef x():\n    os.getenv('KEY')\n    Order.objects.all()\n"
    g = Graph({"vendor/lib.py": source, "main.py": "from vendor.lib import x\n\ndef go():\n    x()\n"})
    g.files["vendor/lib.py"].set_aside()
    linked = link(g.files, {})
    assert not linked.endpoints and not linked.entry_points and {(e.kind, e.src_file) for e in linked.edges} == {("imports", "main.py"), ("calls", "main.py")}
    ov = build_overview("x", g.files, {"vendor/lib.py": 12, "main.py": 4}, linked, {})
    assert ov["counts"]["models"] == 0 and ov["counts"]["functions"] == 1 and ov["counts"]["files"] == 2 and ov["lifecycle"] == []


def test_mentioning_a_stored_type_is_not_a_query():
    g = Graph({"m.py": "class Order(models.Model):\n    total = models.IntegerField()\n\ndef show(order: Order) -> str:\n    return str(order.total)\n"})
    assert g.to("show", "queries") == {} and g.to("show", "references") == {"m.py:Order": 1.0}


# ---- queues, events, signals -------------------------------------------------------------------
def test_queues_and_events_are_inferred_by_name():
    g = Graph({"a.js": "function pay() { bus.emit('order.paid', 1); bus.emit('error', 1); }\nbus.on('order.paid', receipt);\nbus.on('error', receipt);\nfunction receipt() {}\n",
               "t.py": "from celery import shared_task\n\n@shared_task\ndef mail(to): pass\n\ndef go():\n    mail.delay('x')\n",
               "s.py": "class Order(models.Model):\n    n = models.IntegerField()\n\n@receiver(post_save, sender=Order)\ndef saved(sender, **kw): pass\n"})
    assert g.to("pay", "publishes") == {"a.js:receipt": 0.7} and g.to("go", "publishes") == {"t.py:mail": 0.95}
    inline = Graph({"b.js": "function mount() { app.emit('mounted', 1); }\nfunction setup() { app.on('mounted', () => go()); }\nfunction go() {}\n"})
    assert "b.js:setup" not in inline.to("mount", "publishes"), "the function that registers a handler is not the handler"
    assert [(e.kind, e.label, g.name(e.dst_symbol)) for e in g.linked.edges if e.provenance == "signal handler"] == [("handles", "post_save", "Order")]


# ---- entry points ------------------------------------------------------------------------------
def starts(files: dict[str, str]) -> list[tuple[str, str, int]]:
    return [(e.file, e.kind, e.line) for e in Graph(files).linked.entry_points]


def test_text_in_comments_does_not_start_a_program():
    doc = '"""Use it like this::\n\n    app = Flask(__name__)\n"""\n# app = Flask(__name__)\nHELP = "app = Flask(x)"\ndef f(): return g()\n'
    assert starts({"src/web/sessions.py": doc}) == []
    assert starts({"main.py": "# start\n\napp = Flask(__name__)\n"}) == [("main.py", "server", 3)]


def test_examples_rank_below_the_library():
    got = starts({"pyproject.toml": "[project]\nname = 'web'\n[project.scripts]\nweb = 'web.cli:main'\n", "src/web/__init__.py": "from .cli import main\n", "src/web/cli.py": "\ndef main(): pass\n", "examples/hello/app.py": "app = Flask(__name__)\n", "docs/conf.py": "if __name__ == '__main__': pass\nf()\n"})
    assert [x[0] for x in got] == ["src/web/cli.py", "src/web/__init__.py", "examples/hello/app.py", "docs/conf.py"] and got[0] == ("src/web/cli.py", "program", 2)


EVENTS = {
    "bullmq": {"q.ts": "import { Queue } from 'bullmq';\nexport const mails = new Queue('mails');\n", "a.ts": "import { mails } from './q';\nexport async function order() { await mails.add('welcome', {}); }\n",
               "w.ts": "import { Worker } from 'bullmq';\nnew Worker('mails', deliver, { connection });\nasync function deliver(job) {}\n"},
    "rq": {"a.py": "from jobs import deliver\n\ndef order(queue):\n    queue.enqueue(deliver, 1)\n", "jobs.py": "def deliver(x): pass\n"},
    "celery by name": {"a.py": "def order(app):\n    app.send_task('shop.jobs.deliver', args=[1])\n", "shop/jobs.py": "from celery import shared_task\n\n@shared_task\ndef deliver(x): pass\n"},
    "sidekiq": {"a.rb": "def order\n  DeliverJob.perform_async(1)\nend\n", "b.rb": "class DeliverJob\n  def perform(x)\n  end\nend\n"},
    "laravel job": {"a.php": "<?php\nfunction order() { Deliver::dispatch(1); }\n", "app/Jobs/Deliver.php": "<?php\nnamespace App\\Jobs;\nclass Deliver { public function handle() {} }\n"},
    "laravel event": {"a.php": "<?php\nfunction order() { event(new Paid(1)); }\n", "app/Events/Paid.php": "<?php\nnamespace App\\Events;\nclass Paid {}\n", "app/Listeners/Mail.php": "<?php\nuse App\\Events\\Paid;\nclass Mail { public function handle(Paid $event) {} }\n"},
    "spring event": {"A.java": "class Paid {}\nclass A {\n  void order() { publisher.publishEvent(new Paid()); }\n}\nclass B {\n  @EventListener\n  void deliver(Paid p) {}\n}\n"},
    "spring kafka": {"A.java": "class A {\n  void order() { kafkaTemplate.send(\"paid\", 1); }\n}\nclass B {\n  @KafkaListener(topics = \"paid\")\n  void deliver(String p) {}\n}\n"},
    "django signal": {"s.py": "from django.dispatch import Signal\npaid = Signal()\n", "a.py": "from s import paid\n\ndef order():\n    paid.send(sender=None)\n", "b.py": "from django.dispatch import receiver\nfrom s import paid\n\n@receiver(paid)\ndef deliver(sender, **kw): pass\n"},
    "mediatr": {"A.cs": "public class Paid {}\npublic class A { public void order() { _mediator.Publish(new Paid()); } }\npublic class B : INotificationHandler<Paid> { public void Handle(Paid p) {} }\n"},
    "kafkajs": {"a.js": "async function order() { await producer.send({ topic: 'paid', messages: [] }); }\n", "b.js": "async function deliver() { await consumer.subscribe({ topics: ['paid'] }); }\n"},
    "rabbitmq": {"a.py": "def order(channel):\n    channel.basic_publish(exchange='', routing_key='paid', body='')\n", "b.py": "def deliver(ch, m, p, b): pass\n\ndef main(channel):\n    channel.basic_consume(queue='paid', on_message_callback=deliver)\n"},
    "nats": {"a.go": "package a\n\nfunc order(nc *nats.Conn) { nc.Publish(\"paid\", nil) }\n\nfunc deliver(m *nats.Msg) {}\n\nfunc main() { nc.Subscribe(\"paid\", deliver) }\n"},
}


@pytest.mark.parametrize("way", EVENTS)
def test_a_sender_leads_to_the_function_that_runs(way):
    g = Graph(EVENTS[way])
    rows = [e for e in g.linked.edges if e.kind == "publishes"]
    assert [(g.name(e.src_symbol).split(".")[-1], g.name(e.dst_symbol).split(".")[-1].lower()) for e in rows] in ([("order", "deliver")], [("order", "handle")], [("order", "perform")])
    assert not [e for e in g.linked.edges if e.kind == "calls" and e.dst_symbol == rows[0].dst_symbol and e.src_symbol == rows[0].src_symbol]


def test_an_event_without_a_receiver_keeps_its_name():
    g = Graph({"a.js": "function pay() { bus.emit('order.paid', 1); }\nfunction log() {}\nother.on('user.gone', log);\nfunction edit() { editor.trigger('test', 'type'); }\n", "b.php": "<?php\nfunction go($x) { $x->dispatch(new Thing()); }\nclass Thing {}\n"})
    rows = {(e.kind, g.name(e.src_symbol), e.dst_file, e.dst_symbol, e.label) for e in g.linked.edges if e.kind in ("publishes", "handles")}
    assert rows == {("publishes", "pay", "a.js", None, "order.paid"), ("handles", "log", "a.js", None, "user.gone")}


ACCESS = {
    "django": {"m.py": "class Order(models.Model):\n    n = models.IntegerField()\n\ndef read():\n    return Order.objects.filter(n=1)\n\ndef write():\n    Order.objects.bulk_create([])\n\ndef make():\n    o = Order(n=1)\n    o.save()\n"},
    "sqlalchemy": {"m.py": "class Order(Base):\n    __tablename__ = 'orders'\n    id = Column(Integer)\n\ndef read(db):\n    return db.query(Order).all()\n\ndef write(db):\n    db.execute(insert(Order))\n\ndef make(db):\n    db.add(Order())\n"},
    "sql": {"s.sql": "CREATE TABLE orders (\n  id INT\n);\n", "m.py": "def read(db):\n    db.execute('SELECT * FROM orders WHERE id = 1')\n\ndef write(db):\n    db.execute('DELETE FROM orders WHERE id = 1')\n\ndef make(db):\n    db.execute('INSERT INTO orders (id) VALUES (1)')\n"},
    "spring data": {"A.java": "@Entity\nclass Order {\n  private Long id;\n}\ninterface OrderRepo extends JpaRepository<Order, Long> {}\nclass Shop {\n  private final OrderRepo repo;\n  void read() { repo.findAll(); }\n  void write() { repo.deleteById(1); }\n  void make(Order o) { repo.save(o); }\n}\n"},
}


@pytest.mark.parametrize("way", ACCESS)
def test_queries_say_whether_they_read_or_write(way):
    g = Graph(ACCESS[way])
    got = {g.name(e.src_symbol).split(".")[-1]: e.label for e in g.linked.edges if e.kind == "queries"}
    assert got == {"read": "reads", "write": "writes", "make": "writes"}


DJANGO = "class Order(models.Model):\n    n = models.IntegerField()\n\n    def close(self):\n        self.save()\n\n"
OBJECTS = {
    "django, from a query": ({"m.py": DJANGO + "def go(pk):\n    order = Order.objects.get(pk=pk)\n    order.n = 2\n    order.save()\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "django, from a shortcut": ({"m.py": DJANGO + "def go(pk):\n    order = get_object_or_404(Order, pk=pk)\n    order.delete()\n"}, "go", {"reads": 0.85, "writes": 0.8}),
    "django, annotated": ({"m.py": DJANGO + "def go(order: Order):\n    order.refresh_from_db()\n"}, "go", {"reads": 0.8}),
    "django, itself": ({"m.py": DJANGO}, "Order.close", {"writes": 0.95}),
    "sqlalchemy": ({"m.py": "class Order(Base):\n    __tablename__ = 'orders'\n    id = Column(Integer)\n\ndef go(session, pk):\n    order = session.get(Order, pk)\n    session.delete(order)\n"}, "go", {"reads": 0.85, "writes": 0.8}),
    "jpa": ({"A.java": "@Entity\nclass Order {\n  private Long id;\n}\nclass Shop {\n  void go(Order o) { entityManager.persist(o); }\n}\n"}, "Shop.go", {"writes": 0.95}),
    "active record": ({"a.rb": "class Order < ApplicationRecord\nend\ndef go(id)\n  order = Order.find(id)\n  order.save!\nend\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "eloquent": ({"a.php": "<?php\nclass Order extends Model {}\nfunction go($id) { $order = Order::find($id); $order->save(); }\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "django, one of many": ({"m.py": DJANGO + "def go():\n    for order in Order.objects.filter(n=1):\n        order.save()\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "django, through a variable": ({"m.py": DJANGO + "def go():\n    found = Order.objects.all()\n    for order in found:\n        order.delete()\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "django, comprehension": ({"m.py": DJANGO + "def go():\n    return [o.save() for o in Order.objects.all()]\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "active record, one of many": ({"a.rb": "class Order < ApplicationRecord\nend\ndef go\n  Order.where(id: 1).each do |order|\n    order.destroy\n  end\nend\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "eloquent, one of many": ({"a.php": "<?php\nclass Order extends Model {}\nfunction go() { foreach (Order::all() as $order) { $order->delete(); } }\n"}, "go", {"reads": 0.95, "writes": 0.8}),
    "typeorm, one of many": ({"a.ts": "@Entity()\nclass Order { id: number }\nclass Shop {\n  constructor(private orders: Repository<Order>) {}\n  async go() { for (const o of await this.orders.find()) { await o.remove(); } }\n}\n"}, "Shop.go", {"reads": 0.85, "writes": 0.8}),
    "jpa, one of many": ({"A.java": "@Entity\nclass Order {\n  private Long id;\n}\ninterface OrderRepo extends JpaRepository<Order, Long> {}\nclass Shop {\n  private final OrderRepo repo;\n  void go() { for (Order o : repo.findAll()) { entityManager.remove(o); } }\n}\n"}, "Shop.go", {"reads": 0.85, "writes": 0.8}),
    "typeorm": ({"a.ts": "@Entity()\nclass Order { id: number }\nclass Shop {\n  constructor(private orders: Repository<Order>) {}\n  async go(o: Order) { await this.orders.save(o); }\n}\n"}, "Shop.go", {"writes": 0.85}),
}


@pytest.mark.parametrize("orm", OBJECTS)
def test_changing_one_object_writes_its_model(orm):
    files, caller, expected = OBJECTS[orm]
    g = Graph(files)
    got = {e.label: e.confidence for e in g.linked.edges if e.kind == "queries" and g.name(e.src_symbol) == caller and g.name(e.dst_symbol) == "Order"}
    assert got == expected


def test_saving_something_else_writes_no_model():
    g = Graph({"m.py": DJANGO + "def go(form, pk):\n    order = Order.objects.get(pk=pk)\n    form.save()\n    items.add(order)\n"})
    assert [e.label for e in g.linked.edges if e.kind == "queries" and g.name(e.src_symbol) == "go"] == ["reads"]


def test_keeping_a_promise_is_not_inheriting():
    files = {"A.java": "interface Shape { void area(); }\ninterface Round extends Shape {}\nclass Base {}\nclass Circle extends Base implements Round { public void area() {} }\n",
             "p.py": "from typing import Protocol\n\nclass Sized(Protocol):\n    def size(self): ...\n\nclass Box(Sized):\n    def size(self): return 1\n",
             "l.rs": "trait Draw { fn draw(&self); }\nstruct Pen;\nimpl Draw for Pen { fn draw(&self) {} }\n", "g/g.go": "package g\ntype Store interface { Save() }\ntype Disk struct{}\nfunc (d Disk) Save() {}\n"}
    g = Graph(files)
    rows = {(g.name(e.src_symbol), e.kind, g.name(e.dst_symbol)) for e in g.linked.edges if e.kind in ("inherits", "implements")}
    assert rows == {("Round", "inherits", "Shape"), ("Circle", "inherits", "Base"), ("Circle", "implements", "Round"), ("Box", "implements", "Sized"), ("Pen", "implements", "Draw"), ("Disk", "implements", "Store")}


@pytest.mark.parametrize("files,first", [
    ({"package.json": '{"name": "x"}', "index.js": "module.exports = require('./lib/x');\n", "lib/x.js": ""}, ("index.js", "library")),
    ({"package.json": '{"bin": {"x": "cli.js"}, "main": "lib/x"}', "cli.js": "", "lib/x.js": ""}, ("cli.js", "program")),
    ({"package.json": '{"scripts": {"start": "node --watch server.js"}}', "server.js": "", "index.js": ""}, ("server.js", "program")),
    ({"go.mod": "module acme.dev/web\n", "web.go": "package web\nfunc New() {}\n", "util.go": "package web\n"}, ("web.go", "library")),
    ({"artisan": "#!/usr/bin/env php\n<?php\n", "public/index.php": "<?php\n"}, ("public/index.php", "server")),
    ({"src/main/java/org/samples/App.java": "class App { public static void main(String[] a) {} }\n"}, ("src/main/java/org/samples/App.java", "program")),
    ({"src/lib.rs": "pub fn a() {}\n"}, ("src/lib.rs", "library")),
])
def test_conventional_entry_points(files, first):
    assert starts(files)[0][:2] == first and Graph(files).linked.entry_points[0].rank < 5


# ---- templates ---------------------------------------------------------------------------------
TEMPLATES = {
    "jinja": ("page.html", "{% extends 'a' %}\n<ul class=\"{{ c }}\" {% if x %}hidden{% endif %}>\n{% for i in xs %}<li id=\"row\">{{ i }}</li>{% endfor %}\n</ul>\n"),
    "liquid with front matter": ("index.html", "---\nlayout: <default>\n---\n<a href={{ site.url }}>{{ page.title | escape }}</a>\n<p id=\"row\"></p>\n"),
    "erb": ("page.html.erb", "<% @orders.each do |o| %>\n<li id=\"row\" class=\"<%= o.css %>\"><%= o.id %></li>\n<% end %>\n"),
    "ejs": ("page.ejs", "<% if (a < b) { %><p id=\"row\"><%- body %></p><% } %>\n"),
    "blade": ("page.blade.php", "@if (count($a) > 1)\n<p id=\"row\" title=\"{{ $a }}\">{!! $b !!}</p>\n@endif\n"),
}


@pytest.mark.parametrize("kind", TEMPLATES)
def test_template_tags_do_not_break_the_page(kind):
    path, src = TEMPLATES[kind]
    g = Graph({path: src})
    pf = g.files[path]
    assert pf.language == "html" and not pf.has_errors
    line = next(i for i, ln in enumerate(src.splitlines(), 1) if 'id="row"' in ln)
    assert [(s.name, s.start_line) for s in pf.symbols] == [("#row", line)]


def test_header_and_footer_fragments_are_not_reported_as_broken():
    g = Graph({"header.html": "<html><body><h1>x</h1>\n", "footer.html": "</body></html>\n"})
    assert not any(pf.has_errors for pf in g.files.values()) and "fragment" in g.files["footer.html"].note


# ---- fields of models --------------------------------------------------------------------------
MODELS = {
    "java": "@Entity\nclass Owner extends Person {\n  @Column\n  private String city;\n  @OneToMany(cascade = CascadeType.ALL)\n  private final List<Pet> pets = new ArrayList<>();\n  Pet find(String n) {\n    Pet pet = null;\n    for (Pet p : pets) {\n      Pet other = p;\n    }\n    return null;\n  }\n}\n",
    "kotlin": "@Entity\nclass Owner(val city: String, val pets: List<Pet>) {\n  fun find(): Pet {\n    val pet: Pet = x\n    return pet\n  }\n}\n",
    "typescript": "@Entity()\nclass Owner {\n  @Column({\n    type: 'varchar',\n  })\n  city: string;\n  @OneToMany(() => Pet, p => p.owner)\n  pets: Pet[];\n  find() {\n    const o = {\n      pet: null,\n    };\n    switch (o) {\n      default: go();\n    }\n  }\n}\n",
    "python": "class Owner(models.Model):\n    city = models.CharField()\n    pets = models.ManyToManyField('Pet')\n\n    def find(self):\n        pet = models.CharField()\n        return pet\n",
    "prisma": "model Owner {\n  city String\n  pets Pet[]\n}\n",
}


@pytest.mark.parametrize("lang", MODELS)
def test_variables_of_methods_are_not_fields(lang):
    pf = parse_source(lang, MODELS[lang].encode())
    owner = next(s for s in pf.symbols if s.name == "Owner")
    assert [f["name"] for f in owner.meta["fields"]] == ["city", "pets"]
    if lang != "kotlin":
        assert owner.meta["refs"] == ["Pet"]


def test_inline_route_handlers_are_named_after_the_route():
    g = Graph({"app.js": "const app = express();\napp.get('/', auth, function (req, res) {\n  res.send(find());\n});\nfunction find() {}\nrouter.route('/a').post((q, r) => { find(); });\ncache.get('/x', () => find());\n"})
    assert g.to("GET / handler") == {"app.js:find": 1.0} and g.to("POST /a handler") == {"app.js:find": 1.0}
    assert {(e.method, g.name(e.handler)) for e in g.linked.endpoints} >= {("GET", "GET / handler"), ("POST", "POST /a handler")}
    assert [s.name for s in g.files["app.js"].symbols if s.meta.get("route")] == ["GET / handler", "POST /a handler"]


# ---- requests in tests -------------------------------------------------------------------------
def asked(files: dict[str, str]) -> dict[str, str]:
    """Function that sends a request -> function that answers it."""
    g = Graph(files)
    return {g.name(e.src_symbol): f"{e.dst_file}:{g.name(e.dst_symbol)}" for e in g.linked.edges if e.kind == "requests"}


FLASK = "from flask import Flask\n"


def test_each_test_talks_to_its_own_application():
    here = FLASK + "def test_a():\n    app = Flask(__name__)\n    @app.route('/')\n    def index(): pass\n    client = app.test_client()\n    client.get('/')\n\ndef test_b():\n    app = Flask(__name__)\n    app.add_url_rule('/', view_func=other)\n    client.get('/')\n\ndef other(): pass\n\ndef test_c(client):\n    client.get('/')\n"
    got = asked({"tests/test_x.py": here, "examples/shop/app.py": FLASK + "app = Flask(__name__)\n@app.route('/')\ndef home(): pass\n", "src/web/__init__.py": ""})
    assert got == {"test_a": "tests/test_x.py:test_a.index", "test_b": "tests/test_x.py:other"}, "test_c builds no route, and the example is another program"


def test_a_fixture_leads_to_the_application_under_test():
    shop = "from flask import Flask\ndef create_app():\n    app = Flask(__name__)\n    from . import blog\n    app.register_blueprint(blog.bp)\n    return app\n"
    files = {"shop/__init__.py": shop, "shop/blog.py": "from flask import Blueprint\nbp = Blueprint('blog', __name__)\n@bp.route('/')\ndef index(): pass\n", "tests/conftest.py": "from shop import create_app\n", "tests/test_blog.py": "def test_index(client):\n    client.get('/')\n",
             "other/__init__.py": FLASK + "app = Flask(__name__)\n@app.route('/')\ndef stranger(): pass\n"}
    assert asked(files) == {"test_index": "shop/blog.py:index"}


def test_examples_have_their_own_tests():
    files = {f"examples/{n}/{p}": s for n in ("one", "two") for p, s in {f"{n}/__init__.py": FLASK + f"app = Flask(__name__)\n@app.route('/')\ndef {n}_home(): pass\n", "tests/conftest.py": f"from {n} import app\n", "tests/test_it.py": f"def test_{n}(client):\n    client.get('/')\n"}.items()}
    assert asked(files) == {"test_one": "examples/one/one/__init__.py:one_home", "test_two": "examples/two/two/__init__.py:two_home"}


def test_equally_good_routes_are_not_guessed():
    two = "app = express();\napp.get('/x', a);\nfunction a() {}\n"
    assert asked({"one.js": two, "two.js": two, "web.ts": "export function load() { return fetch('/x'); }\n"}) == {}
    assert asked({"one.js": two, "web.ts": "export function load() { return fetch('/x'); }\n"}) == {"load": "one.js:a"}


def test_an_interface_still_finds_its_server_in_another_language():
    api = "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/api/items')\ndef items(): pass\n"
    assert asked({"api/main.py": api, "web/api.ts": "export function load() { return fetch('/api/items'); }\n", "web/e2e/load.spec.ts": "export function check() { return fetch('/api/items'); }\n"}) == {"load": "api/main.py:items", "check": "api/main.py:items"}


def test_routes_of_an_application_wide_framework_need_no_import():
    files = {"src/main/java/A.java": "@Controller\nclass A {\n  @GetMapping(\"/a\")\n  String a() { return \"\"; }\n}\n", "shop/urls.py": "from . import views\nurlpatterns = [path('list', views.listing)]\n", "shop/__init__.py": "", "shop/views.py": "def listing(r): pass\n",
             "shop/tests/test_v.py": "def test_list(client):\n    client.get('/list')\n"}
    assert asked(files) == {"test_list": "shop/views.py:listing"}


def test_the_function_that_registers_a_route_is_not_its_handler():
    files = {"tests/test_x.py": FLASK + "def test_a():\n    app = Flask(__name__)\n    app.add_url_rule('/', view_func=make_view())\n    client = app.test_client()\n    client.get('/')\n"}
    assert asked(files) == {"test_a": "tests/test_x.py:"}, "the route is known, its handler is not"


def test_tables_of_migrations_are_stored_data_and_not_functions():
    """Laravel and Rails write the columns in a migration, not in the class of the model."""
    from codescope.intel.linking import link
    from codescope.intel.parsing import parse_source

    php = b"""<?php
return new class extends Migration {
    public function up(): void
    {
        Schema::create('sessions', function (Blueprint $table) {
            $table->string('id')->primary();
            $table->foreignId('user_id')->constrained('users');
            $table->index(['id']);
        });
        Schema::create('users', function (Blueprint $table) {
            $table->id();
            $table->timestamps();
        });
    }
};
"""
    ruby = b"""ActiveRecord::Schema.define do

  create_table "pets", force: :cascade do |t|
    t.string "name", null: false
    t.index ["name"]
  end
end
"""
    files = {"database/a.php": parse_source("php", php), "db/schema.rb": parse_source("ruby", ruby),
             "app/b.php": parse_source("php", b"<?php\nfunction go($user) { return $user->sessions(); }\n"), "app/go.rb": parse_source("ruby", b"def go(x)\n  x.pets\n  pets(1)\nend\n")}
    tables = {s.name: (s.start_line, s.end_line, [f["name"] for f in s.meta["fields"]]) for f in files.values() for s in f.symbols if s.kind == "table"}
    assert tables == {"sessions": (5, 9, ["id", "user_id"]), "users": (10, 13, ["id", "created_at", "updated_at"]), "pets": (3, 6, ["name"])}
    edges = link(files).edges
    assert [(e.kind, e.label) for e in edges if e.dst_symbol and files[e.dst_file].symbols[e.dst_symbol[1]].kind == "table"] == [("relates", "users")]  # a method of the same name is not the table


def test_routers_that_are_connected_in_a_loop_get_the_prefix():
    from codescope.intel.linking import link
    from codescope.intel.parsing import parse_source

    main = b"""from fastapi import APIRouter, FastAPI
from . import orders, users

app = FastAPI()
api = APIRouter(prefix="/api")
for r in (orders.router, users.router):
    api.include_router(r)
app.include_router(api)
"""
    one = b"""from fastapi import APIRouter
router = APIRouter()

@router.get("/%s")
def show():
    return 1
"""
    out = link({n: parse_source("python", s) for n, s in {"app/__init__.py": b"", "app/main.py": main, "app/orders.py": one % b"orders", "app/users.py": one % b"users"}.items()})
    assert sorted(e.path for e in out.endpoints) == ["/api/orders", "/api/users"]


def test_a_name_with_something_before_it_is_not_the_bare_name():
    """Found by a compiler index: ``typing.Mapping`` was called a proven use of the class ``Mapping`` in the same file."""
    from codescope.intel.linking import link
    from codescope.intel.parsing import parse_source

    def seen(lang: str, files: dict[str, bytes]) -> set[tuple[int, str]]:
        parsed = {n: parse_source(lang, s) for n, s in files.items()}
        return {(e.line, e.dst_file) for e in link(parsed).edges if e.kind == "references"}

    py = b"""import typing
import typing as t
from . import other

class Mapping:
    pass

class Box:
    x: typing.Mapping[str, int]

def go(a: t.Mapping, b: typing.Mapping):
    return isinstance(a, typing.Mapping)

def near(a: Mapping): ...
def far(a: other.Mapping): ...
"""
    assert seen("python", {"p/__init__.py": b"", "p/a.py": py, "p/other.py": b"class Mapping:\n    pass\n"}) == {(14, "p/a.py"), (15, "p/other.py")}
    assert seen("go", {"a.go": b"package a\n\nimport \"net/http\"\n\ntype Writer struct{}\n\nfunc one(w http.Writer) {}\nfunc two(w Writer) {}\n"}) == {(8, "a.go")}
    assert seen("csharp", {"a.cs": b"class Customer {}\nclass Shop {\n  void One(Order order) { Show(order.Customer); }\n  void Two(Customer c) {}\n}\n"}) == {(4, "a.cs")}


def test_a_package_that_is_imported_by_name_is_followed():
    """``from db import models`` where ``models`` is a folder: what stands behind it is found, also inside a function."""
    from codescope.intel.linking import link
    from codescope.intel.parsing import parse_source

    use = b"from db import models\n\ndef go(f):\n    models.save(f)\n    return isinstance(f, models.Star)\n"
    inner = b"def go(f):\n    from db import models\n    models.save(f)\n    return isinstance(f, models.Star)\n"
    files = {"db/__init__.py": b"", "db/models/__init__.py": b"from .fields import *\nfrom .fields import save\n", "db/models/fields.py": b"class Star: pass\n\ndef save(x): pass\n", "top.py": use, "inner.py": inner}
    edges = link({n: parse_source("python", s) for n, s in files.items()}).edges
    assert {(e.src_file, e.kind, e.label or "save") for e in edges if e.dst_symbol and e.dst_file == "db/models/fields.py"} == {(f, k, n) for f in ("top.py", "inner.py") for k, n in (("calls", "save"), ("references", "Star"))}


def _linked(files: dict[str, tuple[str, str]]):
    from codescope.intel.linking import link
    from codescope.intel.parsing import parse_source

    parsed = {n: parse_source(lang, s.encode()) for n, (lang, s) in files.items()}
    out = link(parsed)
    name = lambda r: r and parsed[r[0]].symbols[r[1]].name  # noqa: E731
    return out, {(e.kind, name(e.src_symbol), name(e.dst_symbol), e.confidence >= 0.95) for e in out.edges if e.kind != "imports"}


def test_cpp_fields_with_notes_and_classes_written_in_one_file():
    code = "class Keeper {\n public:\n  void feed();\n  void rest(int a) REQUIRES(m_);\n};\nvoid Keeper::feed() {}\nvoid Keeper::rest(int a) { feed(); }\nclass Zoo {\n  void run() { k_->feed(); }\n  Keeper* k_ GUARDED_BY(m_);\n};\n"
    _, rows = _linked({"a.cc": ("cpp", code)})
    assert {("calls", "run", "feed", True), ("calls", "rest", "feed", True)} <= rows
    from codescope.intel.templates import neutralise

    kept = b"static int FOO(int x);\n  if (x) CHECK(y);\n  return FOO(x);\n  int a = FOO(b);\nfoo_t BAR(z);\n"
    assert neutralise("cpp", kept) == kept


def test_express_chains_over_several_lines_and_tables_of_routers():
    r = "const express = require('express');\nconst c = require('./c');\nconst auth = require('./auth');\nconst router = express.Router();\nrouter\n  .route('/')\n  .post(auth('x'), c.add)\n  .get(auth('y'), c.list);\nmodule.exports = router;\n"
    c = "const add = (req, res) => { res.send(1); };\nconst list = (req, res) => { res.send(1); };\nmodule.exports = { add, list };\n"
    index = "const express = require('express');\nconst petRoute = require('./r');\nconst router = express.Router();\nconst all = [\n  { path: '/pets', route: petRoute },\n];\nall.forEach((r) => {\n  router.use(r.path, r.route);\n});\nmodule.exports = router;\n"
    out, rows = _linked({"r.js": ("javascript", r), "c.js": ("javascript", c), "index.js": ("javascript", index), "auth.js": ("javascript", "const auth = (x) => (req, res, next) => { next(); };\nmodule.exports = auth;\n"),
                         "app.js": ("javascript", "const express = require('express');\nconst app = express();\napp.use('/v1', require('./index'));\napp.listen(3);\n")})
    assert {(e.method, e.path) for e in out.endpoints} == {("GET", "/v1/pets"), ("POST", "/v1/pets")}
    assert {r for r in rows if r[0] == "guards"} == {("guards", "auth", "add", True), ("guards", "auth", "list", True)}


def test_go_routes_with_a_list_of_methods_and_without_a_leading_slash():
    code = 'package main\n\nimport "github.com/labstack/echo/v4"\n\nfunc list(c echo.Context) error { return nil }\nfunc check(n echo.HandlerFunc) echo.HandlerFunc { return n }\nfunc main() {\n\te := echo.New()\n\tg := e.Group("/api")\n\tg.Match([]string{"GET", "PUT"}, "/pets", list)\n\tg.GET("dogs", list, check)\n\tclient.GET("cats", list)\n}\n'
    out, _ = _linked({"m.go": ("go", code)})
    assert {(e.method, e.path, e.handler_name) for e in out.endpoints} == {("GET", "/api/pets", "list"), ("PUT", "/api/pets", "list"), ("GET", "/api/dogs", "list")}


def test_dependencies_behind_an_annotated_type():
    deps = "from typing import Annotated\nfrom fastapi import Depends\n\ndef get_keeper():\n    return 'k'\n\nKeeper = Annotated[\n    str, Depends(get_keeper)\n]\n\nclass Body: pass\n"
    _, rows = _linked({"deps.py": ("python", deps), "a.py": ("python", "from fastapi import FastAPI\nfrom deps import Body, Keeper\napp = FastAPI()\n\n@app.get('/pets')\ndef pets(k: Keeper, b: Body):\n    return 1\n")})
    assert {r for r in rows if r[0] == "guards"} == {("guards", "get_keeper", "pets", True)}


def test_ruby_methods_without_arguments_are_calls_unless_a_variable_has_the_name():
    code = "class Pets\n  def go(kind, *all)\n    @x = pet_params[:kind]\n    show long_name.strip\n    y = 1\n    kind.to_s + all.first + y\n    [1].each { |pet| pet.go }\n  end\n  def pet_params; end\n  def long_name; end\n  def kind; end\n  def all; end\n  def y; end\n  def pet; end\nend\n"
    _, rows = _linked({"a.rb": ("ruby", code)})
    assert {r[2] for r in rows if r[0] == "calls"} == {"pet_params", "long_name"}


def test_a_router_that_is_made_in_one_file_and_used_in_another_keeps_its_prefix():
    """Found on unseen projects: 17 of 35 addresses lacked their beginning and were called certain."""
    out, _ = _linked({"app/__init__.py": ("python", "from flask import Flask\n\ndef create_app():\n    app = Flask(__name__)\n    from .pets import bp as pets_bp\n    app.register_blueprint(pets_bp, url_prefix='/pets')\n    return app\n"),
                      "app/pets/__init__.py": ("python", "from flask import Blueprint\nbp = Blueprint('pets', __name__)\nfrom . import routes\n"),
                      "app/pets/routes.py": ("python", "from . import bp\nfrom app.pets import bp as again\n\n@bp.route('/list')\ndef show():\n    return 1\n\n@again.get('/two')\ndef two():\n    return 1\n")})
    assert {(e.path, e.confidence >= 0.95) for e in out.endpoints} == {("/pets/list", True), ("/pets/two", True)}


def test_a_router_name_of_go_that_is_used_again_does_not_take_the_middleware_along():
    code = 'package main\n\nimport "github.com/gin-gonic/gin"\n\nfunc a(c *gin.Context) {}\nfunc h(c *gin.Context) {}\nfunc h2(c *gin.Context) {}\nfunc main() {\n\te := gin.New()\n\t{\n\t\tr := e.Group("/one")\n\t\tr.Use(a)\n\t\tr.GET("/x", h)\n\t}\n\t{\n\t\tr := e.Group("/two")\n\t\tr.GET("/y", h2)\n\t}\n}\n'
    out, rows = _linked({"m.go": ("go", code)})
    assert {(e.path, e.handler_name) for e in out.endpoints} == {("/one/x", "h"), ("/two/y", "h2")}
    assert {r[1:3] for r in rows if r[0] == "guards"} == {("a", "h")}


def test_forms_of_calls_that_were_missed_on_unseen_projects():
    _, c = _linked({"p.c": ("c", "PET_PUBLIC(int) feed(int a) { return a; }\nPET_PUBLIC(const char *) name(void)\n{\n  feed(1);\n  return 0;\n}\n")})
    assert ("calls", "name", "feed", True) in c
    _, go = _linked({"n.go": ("go", "package main\n\ntype T struct{ a int }\n\nfunc (t *T) Run() {}\nfunc (t T) Stop() {}\nfunc z() {\n\t(&T{}).Run()\n\tT{a: 1}.Stop()\n}\n")})
    assert {("calls", "z", "Run", True), ("calls", "z", "Stop", True)} <= go
    _, ts = _linked({"db.ts": ("typescript", "function find(s: string) { return s; }\nconst keep = (s: string) => s;\nexport const db = { find, save: keep };\n"),
                     "u.ts": ("typescript", "import { db } from './db';\nconst { find, save: store } = db;\nexport function go() { return find(store('x')); }\nexport function own(find: any) { return find(1); }\n")})
    assert {r[1:3] for r in ts if r[0] == "calls" and r[1]} == {("go", "find"), ("go", "keep")}
    _, cs = _linked({"e.cs": ("csharp", "static class PetText {\n  public static int Age(this Pet p, int n) { return n; }\n}\nclass Pet {}\nclass Use {\n  void Go(Pet p) { p.Age(1); }\n}\n")})
    assert ("calls", "Go", "Age", True) in cs


@pytest.mark.parametrize("language, source, wanted", [
    ("typescript", "export const a = (id) => fetch(BASE + '/orders/' + id, { method: 'DELETE' });\n", ("DELETE", "/orders/{}")),
    ("typescript", "export const a = () => axios.post(config.api + '/orders', {});\n", ("POST", "/orders")),
    ("python", "import requests\ndef a(i):\n    return requests.get(BASE + '/orders/' + str(i))\n", ("GET", "/orders/{}")),
    ("typescript", "export const a = (u, v) => fetch(u + v);\n", None),
    ("typescript", "export const a = (n) => fetch(n - '/orders');\n", None),
])
def test_addresses_put_together_with_plus(language, source, wanted):
    assert [(h.method, h.path) for h in parse_source(language, source.encode()).http_calls] == ([wanted] if wanted else [])


def test_settings_under_both_names(monkeypatch):
    from codescope.config import Settings

    monkeypatch.setenv("CODESCOPE_SESSION_DAYS", "3")
    assert Settings().session_days == 3
    monkeypatch.setenv("REPOWEAVE_SESSION_DAYS", "5")
    assert Settings().session_days == 5

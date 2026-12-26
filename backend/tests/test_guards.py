"""What runs in front of a handler, as each framework writes it, and in which order."""

from __future__ import annotations

import pytest
from test_linking import Graph


def guards(g: Graph) -> dict[str, list[str]]:
    """Handler -> guards in running order, with a star when the guard was found in the repository."""
    out: dict[str, list[tuple[int, str]]] = {}
    for e in g.linked.edges:
        if e.kind == "guards":
            at = int(e.provenance.split(", ")[1].split(" of ")[0]) if " of " in e.provenance else 0
            out.setdefault(g.name(e.dst_symbol) or e.dst_file, []).append((at, e.label + ("*" if e.src_symbol else "")))
            assert e.src_file in g.files and e.line > 0
    return {k: [name for _, name in sorted(v)] for k, v in out.items()}


GUARDS = {
    "express": ({"app.js": "const express = require('express');\nconst helmet = require('helmet');\nconst { auth, admin } = require('./auth');\nconst users = require('./users');\nconst app = express();\napp.get('/open', open);\napp.use(helmet());\n"
                           "app.use('/users', auth, users);\napp.use('/admin', admin);\napp.get('/admin/x', panel);\napp.post('/pay', auth, admin, pay);\nfunction open(req, res) {}\nfunction panel(req, res) {}\nfunction pay(req, res) {}\n",
                 "auth.js": "exports.auth = function (req, res, next) { next(); };\nexports.admin = function (req, res, next) { next(); };\n",
                 "users.js": "const router = require('express').Router();\nconst { log } = require('./log');\nrouter.get('/early', early);\nrouter.use(log);\nrouter.get('/:id', show);\nfunction early(req, res) {}\nfunction show(req, res) {}\nmodule.exports = router;\n",
                 "log.js": "exports.log = (req, res, next) => next();\n"},
                {"panel": ["helmet", "admin*"], "pay": ["helmet", "auth*", "admin*"], "early": ["helmet", "auth*"], "show": ["helmet", "auth*", "log*"]}),
    "nestjs": ({"main.ts": "async function boot() {\n  const app = await NestFactory.create(M);\n  app.useGlobalGuards(new KeyGuard());\n}\n", "guards.ts": "export class KeyGuard {}\nexport class RolesGuard {}\n",
                "cats.ts": "import { RolesGuard } from './guards';\n@UseGuards(AuthGuard('jwt'))\n@Controller('cats')\nexport class Cats {\n  @UseGuards(RolesGuard)\n  @Get(':id')\n  one() {}\n  @Get()\n  all() {}\n}\n"},
               {"Cats.one": ["KeyGuard", "AuthGuard", "RolesGuard*"], "Cats.all": ["KeyGuard", "AuthGuard"]}),
    "fastapi": ({"main.py": "from fastapi import FastAPI, Depends\nfrom shop import router\nfrom deps import key\napp = FastAPI()\napp.include_router(router, dependencies=[Depends(key)])\n\n@app.middleware('http')\nasync def timing(request, call_next):\n    return await call_next(request)\n",
                 "deps.py": "def key(): pass\ndef user(): pass\ndef admin(): pass\ndef db(): pass\n",
                 "shop.py": "from fastapi import APIRouter, Depends\nfrom deps import user, admin, db\nrouter = APIRouter(prefix='/shop', dependencies=[Depends(user)])\n\n@router.get('/x', dependencies=[Depends(admin)])\ndef show(s=Depends(db)): pass\n"},
                {"show": ["timing*", "key*", "user*", "admin*", "db*"]}),
    "django": ({"site/__init__.py": "", "site/settings.py": "MIDDLEWARE = [\n    'django.middleware.security.SecurityMiddleware',\n    'site.audit.Audit',\n]\n", "site/audit.py": "class Audit:\n    def __call__(self, r): pass\n",
                "site/urls.py": "from django.urls import path\nfrom django.contrib.auth.decorators import login_required\nfrom . import views\nurlpatterns = [path('a', views.a), path('b', login_required(views.b)), path('c', views.C.as_view())]\n",
                "site/views.py": "from django.contrib.auth.decorators import login_not_required, permission_required\nfrom django.contrib.auth.mixins import LoginRequiredMixin\n\n@login_not_required\n@permission_required('x.y')\ndef a(r): pass\n\ndef b(r): pass\n\nclass C(LoginRequiredMixin, View): pass\n"},
               {"a": ["django.middleware.security.SecurityMiddleware", "site.audit.Audit*", "permission_required"], "b": ["django.middleware.security.SecurityMiddleware", "site.audit.Audit*", "login_required"],
                "C": ["django.middleware.security.SecurityMiddleware", "site.audit.Audit*", "LoginRequiredMixin"]}),
    "django rest": ({"v.py": "from rest_framework.routers import DefaultRouter\nfrom p import IsOwner\nrouter = DefaultRouter()\n\nclass Orders(ViewSet):\n    permission_classes = [IsAuthenticated, IsOwner]\n    def list(self, r): pass\n\nrouter.register('orders', Orders)\n", "p.py": "class IsOwner: pass\n"},
                    {"Orders.list": ["IsAuthenticated", "IsOwner*"], "Orders": ["IsAuthenticated", "IsOwner*"]}),
    "flask": ({"app.py": "from flask import Flask, Blueprint\nfrom functools import wraps\napp = Flask(__name__)\nbp = Blueprint('b', __name__)\n\ndef login_required(f):\n    return f\n\n@bp.before_request\ndef load(): pass\n\n@bp.route('/x')\n@login_required\ndef x(): pass\n\n@app.route('/y')\ndef y(): pass\n\napp.register_blueprint(bp)\n"},
              {"x": ["load*", "login_required*"]}),
    "spring": ({"A.java": "@RestController\n@PreAuthorize(\"hasRole('A')\")\nclass A {\n  @GetMapping(\"/a\")\n  void a() {}\n  @GetMapping(\"/b\")\n  @Secured(\"B\")\n  void b() {}\n}\n", "Audit.java": "@Component\nclass Audit extends OncePerRequestFilter {\n  void doFilterInternal() {}\n}\n",
                "Security.java": "class Security {\n  @Bean\n  SecurityFilterChain chain(HttpSecurity http) { return http.build(); }\n}\n"},
               {"A.a": ["Audit*", "chain*", "PreAuthorize('hasRole('A')')"], "A.b": ["Audit*", "chain*", "PreAuthorize('hasRole('A')')", "Secured('B')"]}),
    "laravel": ({"routes/web.php": "<?php\nuse App\\OrderController;\nRoute::middleware(['auth', 'staff'])->group(function () {\n  Route::get('/orders', [OrderController::class, 'index'])->middleware('throttle:60,1');\n});\nRoute::get('/open', [OrderController::class, 'open']);\n",
                 "app/Kernel.php": "<?php\nclass Kernel {\n  protected $routeMiddleware = [\n    'staff' => \\App\\Http\\Middleware\\Staff::class,\n  ];\n}\n", "app/Staff.php": "<?php\nnamespace App\\Http\\Middleware;\nclass Staff { function handle($r, $next) {} }\n",
                 "app/OrderController.php": "<?php\nnamespace App;\nclass OrderController {\n  function index() {}\n  function open() {}\n}\n"},
                {"OrderController.index": ["auth", "staff*", "throttle"]}),
    "rails": ({"config/routes.rb": "Rails.application.routes.draw do\n  resources :orders, only: [:index, :show]\nend\n", "app/controllers/application_controller.rb": "class ApplicationController\n  before_action :sign_in\n  def sign_in; end\nend\n",
               "app/controllers/orders_controller.rb": "class OrdersController < ApplicationController\n  before_action :load, only: [:show]\n  def index; end\n  def show; end\n  def load; end\nend\n"},
              {"OrdersController.index": ["sign_in*"], "OrdersController.show": ["sign_in*", "load*"]}),
    "gin": ({"main.go": "package main\n\nfunc main() {\n\tr := gin.New()\n\tr.GET(\"/ping\", ping)\n\tr.Use(gin.Recovery())\n\tapi := r.Group(\"/api\", Auth())\n\tapi.GET(\"/x\", Limit(5), x)\n\tother()\n}\n\nfunc other() {\n\tr := gin.New()\n\tr.GET(\"/o\", o)\n}\n\n"
                        "func Auth() gin.HandlerFunc { return nil }\nfunc Limit(n int) gin.HandlerFunc { return nil }\nfunc ping(c *gin.Context) {}\nfunc x(c *gin.Context) {}\nfunc o(c *gin.Context) {}\n"}, {"x": ["gin.Recovery", "Auth*", "Limit*"]}),
    "asp.net": ({"Program.cs": "var app = builder.Build();\napp.UseAuthentication();\napp.UseMiddleware<Audit>();\n", "Audit.cs": "public class Audit { public void Invoke() {} }\n",
                 "Orders.cs": "[Authorize]\n[Route(\"orders\")]\npublic class OrdersController {\n  [HttpGet(\"{id}\")]\n  [Authorize(Roles = \"Admin\")]\n  public void One(int id) {}\n}\n"}, {"OrdersController.One": ["UseAuthentication", "Audit*", "Authorize", "Authorize(Roles = 'Admin')"]}),
}


@pytest.mark.parametrize("framework", GUARDS)
def test_what_runs_before_a_handler(framework):
    files, expected = GUARDS[framework]
    assert guards(Graph(files)) == expected


def test_what_stands_in_front_of_another_application_does_not_count():
    g = Graph({"examples/a/app.js": "const app = express();\napp.use(log);\nfunction log() {}\n", "server.js": "const app = express();\napp.get('/x', x);\nfunction x() {}\n",
               "tests/test_a.py": "def test_one():\n    app = Flask('a')\n\n    @app.before_request\n    def before(): pass\n\n    @app.route('/a')\n    def a(): pass\n\ndef test_two():\n    app = Flask('b')\n\n    @app.route('/b')\n    def b(): pass\n"})
    assert guards(g) == {"test_one.a": ["test_one.before*"]} or guards(g) == {"test_one.a": ["before*"]}


def test_a_guard_of_every_route_is_one_row():
    routes = "".join(f"app.get('/r{i}', h{i});\nfunction h{i}(req, res) {{}}\n" for i in range(70))
    rows = [e for e in Graph({"app.js": "const app = express();\napp.use(log);\nfunction log(req, res, next) {}\n" + routes}).linked.edges if e.kind == "guards"]
    assert [(e.label, e.dst_symbol, e.provenance) for e in rows] == [("log", None, "middleware, runs before 70 handlers")]

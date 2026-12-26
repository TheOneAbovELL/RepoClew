"""One small project for each framework, written for this test, against statements in the language of ``evaluation.frameworks``.

The real projects in ``evaluation/frameworks`` need the network. These say the same things about the same constructs.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from evaluation.frameworks import HERE, Project, read
from repoclew.intel import notebooks

CASES: dict[str, tuple[dict[str, str], str]] = {
    "express: a router built in one expression and exported": ({
        "src/main.ts": "import express from 'express';\nimport routes from './routes';\nconst app = express();\napp.use(routes);\napp.listen(3000);\n",
        "src/routes.ts": "import { Router } from 'express';\nimport tags from './tags';\nconst api = Router().use(tags);\nexport default Router().use('/api', api);\n",
        "src/tags.ts": "import { Router } from 'express';\nimport auth from './auth';\nconst router = Router();\nrouter.get('/tags', auth.required, async (req, res) => { res.json([]); });\nexport default router;\n",
        "src/auth.ts": "const auth = { required: (req, res, next) => next() };\nexport default auth;\n",
    }, "route GET /api/tags\nguard GET /api/tags <- required"),
    "prisma: the model comes before the table of a migration": ({
        "prisma/schema.prisma": "model User {\n  id Int @id\n  posts Post[]\n}\nmodel Post {\n  id Int @id\n  author User @relation(fields: [authorId], references: [id])\n  authorId Int\n}\n",
        "a/migrations/0/schema.prisma": "model User {\n  id Int @id\n}\n",
        "prisma/migrations/1/migration.sql": "CREATE TABLE \"User\" (\n  \"id\" INTEGER NOT NULL\n);\n",
        "src/users.ts": "import prisma from './client';\nexport async function add(name: string) {\n  return prisma.user.create({ data: { name } });\n}\n",
        "src/client.ts": "import { PrismaClient } from '@prisma/client';\nconst prisma = new PrismaClient();\nexport default prisma;\n",
    }, "uses add -> User\nrelates Post User\nuses src/users.ts -> prisma/schema.prisma"),
    "nestjs: middleware for some routes": ({
        "main.ts": "import { NestFactory } from '@nestjs/core';\nasync function start() { const app = await NestFactory.create(AppModule); app.setGlobalPrefix('api'); await app.listen(3000); }\nstart();\n",
        "cats.controller.ts": "import { Controller, Get, Post } from '@nestjs/common';\n@Controller('cats')\nexport class CatsController {\n  @Get()\n  all() { return []; }\n  @Post(':id/feed')\n  feed() { return 1; }\n}\n",
        "cats.module.ts": "import { AuthMiddleware } from './auth.middleware';\nexport class CatsModule {\n  configure(consumer) {\n    consumer.apply(AuthMiddleware).forRoutes({ path: 'cats/:id/feed', method: RequestMethod.POST });\n  }\n}\n",
        "auth.middleware.ts": "export class AuthMiddleware { use(req, res, next) { next(); } }\n",
    }, "route GET /api/cats -> all\nroute POST /api/cats/{id}/feed -> feed\nguard POST /api/cats/{id}/feed <- AuthMiddleware\nnot guard GET /api/cats <- AuthMiddleware"),
    "gin: groups handed to functions of another package": ({
        "go.mod": "module shop\n", "main.go": "package main\n\nimport (\n\t\"github.com/gin-gonic/gin\"\n\t\"shop/users\"\n)\n\nfunc main() {\n\tr := gin.Default()\n\tv1 := r.Group(\"/api\")\n\tusers.Register(v1.Group(\"/users\"))\n\tv1.Use(users.Auth())\n\tusers.Admin(v1.Group(\"/admin\"))\n\tr.Run()\n}\n",
        "users/routes.go": "package users\n\nimport \"github.com/gin-gonic/gin\"\n\nfunc Register(router *gin.RouterGroup) {\n\trouter.POST(\"/login\", Login)\n}\n\nfunc Admin(router *gin.RouterGroup) {\n\trouter.GET(\"\", List)\n}\n\nfunc Auth() gin.HandlerFunc { return nil }\nfunc Login(c *gin.Context) {}\nfunc List(c *gin.Context) {}\n",
        "users/routes_test.go": "package users\n\nimport \"github.com/gin-gonic/gin\"\n\nfunc TestLogin() {\n\tr := gin.New()\n\tRegister(r.Group(\"/elsewhere\"))\n}\n",
    }, "route POST /api/users/login -> Login\nroute GET /api/admin -> List\nroutes 2\nguard GET /api/admin <- Auth\nnot guard POST /api/users/login <- Auth"),
    "echo: a method of a value that a function made": ({
        "go.mod": "module shop\n", "main.go": "package main\n\nimport (\n\t\"github.com/labstack/echo/v4\"\n\t\"shop/handler\"\n)\n\nfunc main() {\n\te := echo.New()\n\tv1 := e.Group(\"/api\")\n\th := handler.NewHandler()\n\th.Register(v1)\n}\n",
        "handler/routes.go": "package handler\n\nimport \"github.com/labstack/echo/v4\"\n\ntype Handler struct{}\n\nfunc NewHandler() *Handler { return &Handler{} }\n\nfunc (h *Handler) Register(v1 *echo.Group) {\n\tuser := v1.Group(\"/user\")\n\tuser.GET(\"\", h.Show)\n}\n\nfunc (h *Handler) Show(c echo.Context) error { return nil }\n",
    }, "route GET /api/user -> Show"),
    "fiber: a method handed on, and a folder without its go.mod": ({
        "main.go": "package main\n\nimport (\n\t\"github.com/gofiber/fiber/v3\"\n\t\"shop/handlers\"\n)\n\nfunc main() {\n\tapp := fiber.New()\n\tapi := app.Group(\"/api\")\n\tusers := handlers.NewUsers()\n\tapi.Patch(\"/users/:id\", users.Update)\n}\n",
        "handlers/users.go": "package handlers\n\ntype Users struct{}\n\nfunc NewUsers() *Users { return &Users{} }\n\nfunc (u *Users) Update(c fiber.Ctx) error { return nil }\n", "models/users.go": "package models\n\ntype Store struct{}\n\nfunc (s *Store) Update(id int) error { return nil }\n",
    }, "route PATCH /api/users/{id} -> Users.Update"),
    "next.js: a handler exported under the names of methods": ({
        "next.config.js": "module.exports = {};\n", "app/api/auth/[...all]/route.ts": "async function handler(request) { return new Response('x'); }\nexport { handler as GET, handler as POST };\n",
    }, "route GET /api/auth/{all} -> handler\nroute POST /api/auth/{all} -> handler"),
    "gorm: a model without tags, and its relations": ({
        "go.mod": "module shop\n", "model.go": "package shop\n\nimport \"gorm.io/gorm\"\n\ntype Article struct {\n\tgorm.Model\n\tAuthor   User\n\tComments []Comment\n}\n\ntype User struct {\n\tgorm.Model\n\tName string\n}\n\ntype Comment struct {\n\tgorm.Model\n\tBody string\n}\n",
    }, "model Comment\nrelates Article User\nrelates Article Comment"),
    "actix and axum: a handler by the name of its module": ({
        "src/main.rs": "mod users;\nuse actix_web::{web, App};\nfn main() {\n    App::new().service(web::scope(\"/api\").service(web::resource(\"users\").route(web::post().to(users::add))));\n}\n",
        "src/users.rs": "pub async fn add() -> String { String::new() }\n",
    }, "route POST /api/users -> add"),
    "laravel: controllers and exceptions written as text": ({
        "composer.json": "{}", "routes/api.php": "<?php\nRoute::resource('articles', 'ArticleController', [\n    'except' => ['create', 'edit']\n]);\n",
        "app/Http/Controllers/ArticleController.php": "<?php\nnamespace App\\Http\\Controllers;\nclass ArticleController extends Controller {\n    public function index() { return 1; }\n    public function destroy($id) { return 1; }\n}\n",
    }, "route GET /api/articles -> ArticleController.index\nroute DELETE /api/articles/{article} -> destroy\nnot route GET /api/articles/create"),
    "rails: a route of the collection and an action with a mark": ({
        "config/routes.rb": "Rails.application.routes.draw do\n  resources :articles, param: :slug, only: [:show, :create] do\n    get :feed, on: :collection\n  end\nend\n",
        "app/controllers/articles_controller.rb": "class ArticlesController < ApplicationController\n  before_action :sign_in!, except: [:show]\n  def show\n  end\n  def create\n  end\n  def feed\n  end\nend\n",
        "app/controllers/application_controller.rb": "class ApplicationController < ActionController::Base\n  def sign_in!\n  end\nend\n",
    }, "route GET /articles/feed -> feed\nroute GET /articles/{slug} -> show\nguard POST /articles <- sign_in!\nnot guard GET /articles/{slug} <- sign_in!"),
    "django: a table through a base in another file, with keys on the next line": ({
        "core/models.py": "from django.db import models\n\nclass Stamped(models.Model):\n    created = models.DateTimeField()\n",
        "shop/models.py": "from django.db import models\nfrom core.models import Stamped\n\nclass Order(Stamped):\n    total = models.IntegerField()\n    owner = models.ForeignKey(\n        'people.Person', on_delete=models.CASCADE\n    )\n",
        "people/models.py": "from django.db import models\nfrom core.models import Stamped\n\nclass Person(Stamped):\n    name = models.CharField(max_length=9)\n\nclass Helper(Exception):\n    pass\n",
    }, "model Order\nrelates Order Person\nnot model Helper"),
    "ef core: ordinary classes that a context stores": ({
        "ShopContext.cs": "using Microsoft.EntityFrameworkCore;\npublic class ShopContext : DbContext {\n    public DbSet<Order> Orders { get; init; }\n    public DbSet<Person> People { get; init; }\n}\n",
        "Order.cs": "public class Order {\n    public int Id { get; set; }\n    public Person Owner { get; set; }\n}\n", "Person.cs": "public class Person {\n    public int Id { get; set; }\n}\npublic class PersonView {\n    public int Id { get; set; }\n}\n",
        "OrdersController.cs": "[Route(\"orders\")]\npublic class OrdersController : Controller {\n    [HttpPost]\n    [Authorize(AuthenticationSchemes = \"x\")]\n    public int Create() { return 1; }\n}\n",
    }, "model Order\nrelates Order Person\nnot model PersonView\nguard POST /orders <- Authorize"),
    "fastapi: a dependency that a function makes": ({
        "main.py": "from fastapi import Depends, FastAPI\nfrom guards import allow\n\napp = FastAPI()\n\n@app.get('/admin')\ndef admin(user=Depends(allow('admin'))):\n    return user\n",
        "guards.py": "def allow(role):\n    def check():\n        return role\n    return check\n",
    }, "guard GET /admin <- allow"),
    "react: routes as elements, and a component around them": ({
        "src/App.jsx": "import { Routes, Route } from 'react-router-dom';\nimport Home from './Home';\nimport { lazy } from 'react';\nconst User = lazy(() => import('./User'));\nexport default function App() {\n  return (\n    <Routes>\n      <Route path=\"/\" element={<Home />} />\n      <Route path=\"admin\" element={<RequireAuth />}>\n        <Route path=\"users/:id\" element={<User />} />\n      </Route>\n    </Routes>\n  );\n}\nfunction RequireAuth() { return null; }\n",
        "src/Home.jsx": "export default function Home() { return <p>Home</p>; }\n", "src/User.jsx": "export default function User() { return <p>User</p>; }\n",
    }, "route GET / -> Home\nroute GET /admin/users/{id} -> User\nrenders App -> Home\nguard GET /admin/users/{id} <- RequireAuth\nnot route GET /RequireAuth"),
    "react: a list of routes": ({
        "src/routes.tsx": "import { createBrowserRouter } from 'react-router-dom';\nimport { Home } from './Home';\nexport const router = createBrowserRouter([\n  { path: '/', element: <Home />, children: [{ path: 'about', lazy: () => import('./About') }, { path: '*', element: <Home /> }] },\n]);\n",
        "src/Home.tsx": "export function Home() { return <p>Home</p>; }\n", "src/About.tsx": "export default function About() { return <p>About</p>; }\n",
    }, "route GET /about -> About\nroutes 2"),
    "vue router: parts of the list in another file": ({
        "src/router.js": "import { createRouter } from 'vue-router';\nimport admin from './admin';\nexport default createRouter({ routes: [\n  { path: '/', component: () => import('@/views/Home.vue') },\n  { path: '/admin', component: () => import('@/views/Home.vue'), children: admin },\n] });\n",
        "src/admin.js": "export default [\n  { path: 'users', component: () => import('@/views/Users.vue') },\n];\n",
        "src/views/Home.vue": "<template><p>Home</p></template>\n", "src/views/Users.vue": "<template><p>Users</p></template>\n",
    }, "route GET / -> Home\nroute GET /admin/users -> Users"),
    "angular: routes, selectors and requests": ({
        "src/main.ts": "import { bootstrapApplication } from '@angular/platform-browser';\nimport { AppComponent } from './app.component';\nbootstrapApplication(AppComponent);\n",
        "src/app.component.ts": "import { Component } from '@angular/core';\n@Component({ selector: 'app-root', templateUrl: './app.component.html' })\nexport class AppComponent {}\n", "src/app.component.html": "<app-top></app-top>\n",
        "src/top.component.ts": "import { Component } from '@angular/core';\n@Component({ selector: 'app-top', template: `<app-menu />` })\nexport class TopComponent {}\n@Component({ selector: 'app-menu', template: '' })\nexport class MenuComponent {}\n",
        "src/app.routes.ts": "import { Routes } from '@angular/router';\nexport const routes: Routes = [\n  { path: 'top', loadComponent: () => import('./top.component').then((m) => m.TopComponent), canActivate: [mustSignIn] },\n  { path: 'shop', loadChildren: () => import('./shop.routes') },\n  { path: '**', redirectTo: '' },\n];\nexport function mustSignIn() { return true; }\n",
        "src/shop.routes.ts": "import { Routes } from '@angular/router';\nimport { TopComponent } from './top.component';\nconst routes: Routes = [{ path: 'cart/:id', component: TopComponent }];\nexport default routes;\n",
    }, "route GET /top -> TopComponent\nroute GET /shop/cart/{id} -> TopComponent\nrenders AppComponent -> TopComponent\nrenders app.component.html -> TopComponent\nrenders TopComponent -> MenuComponent\nguard GET /top <- mustSignIn\nentry src/main.ts"),
    "sveltekit: form actions and a helper with one object": ({
        "svelte.config.js": "export default {};\n", "src/lib/api.js": "const base = 'https://api.example.org';\nasync function send({ method, path, data }) {\n  return fetch(`${base}/${path}`, { method, body: data });\n}\nexport function get(path) { return send({ method: 'GET', path }); }\n",
        "src/routes/item/[id=integer]/+page.svelte": "<p>Item</p>\n", "src/routes/item/[id=integer]/+page.server.js": "import * as api from '$lib/api';\nexport async function load({ params }) { return api.get('tags'); }\nexport const actions = {\n  remove: async ({ params }) => { return 1; },\n};\n",
    }, "route GET /item/{id}\nroute POST /item/{id} -> remove\nrequests load -> GET /tags"),
    "remix: addresses in the names of files": ({
        "app/root.tsx": "export default function App() { return null; }\n", "app/routes/_index.tsx": "export default function Index() { return null; }\n", "app/routes/notes.$noteId_.edit.tsx": "export async function action() { return 1; }\nexport default function Edit() { return null; }\n",
        "app/routes/_auth.login.tsx": "export default function Login() { return null; }\n", "app/routes/health.tsx": "export const loader = async () => 'ok';\n", "app/routes/sitemap[.]xml.tsx": "export const loader = async () => 'x';\n",
    }, "route GET / -> Index\nroute GET /notes/{noteId}/edit -> Edit\nroute POST /notes/{noteId}/edit -> action\nroute GET /login -> Login\nroute GET /health -> loader\nroute GET /sitemap.xml"),
    "nuxt: components by their folder, and server files": ({
        "nuxt.config.ts": "export default defineNuxtConfig({});\n", "components/base/Card.vue": "<template><p>Card</p></template>\n", "components/base/BaseIcon.vue": "<template><i /></template>\n", "pages/index.vue": "<template><BaseCard /><LazyBaseIcon /></template>\n",
        "server/api/orders/[id].get.ts": "export default defineEventHandler(() => 1);\n",
    }, "route GET /\nrenders pages/index.vue -> components/base/Card.vue\nrenders pages/index.vue -> components/base/BaseIcon.vue\nroute GET /api/orders/{id}"),
    "astro: the script, the template and the pages": ({
        "astro.config.mjs": "export default {};\n", "src/pages/index.astro": "---\nimport Card from '../components/Card.astro';\nimport { posts } from '../posts';\nconst all = posts();\n---\n<ul>{all.map((p) => <Card title={p} />)}</ul>\n",
        "src/components/Card.astro": "---\nconst { title } = Astro.props;\n---\n<li>{title}</li>\n", "src/posts.ts": "export function posts() { return ['a']; }\n", "src/pages/feed.json.ts": "export const GET = () => new Response('[]');\n", "src/pages/_hidden.astro": "<p />\n",
    }, "route GET /\nroute GET /feed.json -> GET\nnot route GET /_hidden\nrenders src/pages/index.astro -> Card.astro\ncalls src/pages/index.astro -> posts"),
    "electron: the window and the main process": ({
        "main.js": "const { app, ipcMain } = require('electron');\nfunction readNotes() { return []; }\napp.whenReady().then(() => {\n  ipcMain.handle('notes:read', readNotes);\n});\n",
        "preload.js": "const { contextBridge, ipcRenderer } = require('electron');\nfunction load() { return ipcRenderer.invoke('notes:read'); }\ncontextBridge.exposeInMainWorld('notes', { load });\n",
    }, "sends load -> notes:read\nsends load -> readNotes\nentry main.js"),
    "tauri: a function of the Rust side": ({
        "src/App.tsx": "import { invoke } from '@tauri-apps/api/core';\nexport function App() {\n  const save = () => invoke('save_note', { text: 'x' });\n  return <button onClick={save}>Save</button>;\n}\n",
        "src-tauri/src/main.rs": "#[tauri::command]\nfn save_note(text: String) {}\n\nfn main() {}\n",
    }, "sends App -> save_note"),
    "react native: screens of a navigator": ({
        "package.json": "{\"dependencies\": {\"react-native\": \"0.80\"}}", "index.js": "import { AppRegistry } from 'react-native';\nimport App from './App';\nAppRegistry.registerComponent('shop', () => App);\n",
        "App.js": "import { createNativeStackNavigator } from '@react-navigation/native-stack';\nimport Home from './Home';\nconst Stack = createNativeStackNavigator();\nexport default function App() {\n  return <Stack.Navigator><Stack.Screen name=\"Home\" component={Home} /></Stack.Navigator>;\n}\n", "Home.js": "export default function Home() { return null; }\n",
    }, "renders App -> Home\nentry index.js"),
    "android: the first screen, views and stored data": ({
        "app/src/main/AndroidManifest.xml": "<manifest>\n  <application>\n    <activity android:name=\".MainActivity\">\n      <intent-filter>\n        <action android:name=\"android.intent.action.MAIN\" />\n        <category android:name=\"android.intent.category.LAUNCHER\" />\n      </intent-filter>\n    </activity>\n  </application>\n</manifest>\n",
        "app/src/main/java/shop/MainActivity.kt": "package shop\n\nclass MainActivity : ComponentActivity() {\n    override fun onCreate(state: Bundle?) {\n        setContent { Notes() }\n    }\n}\n\n@Composable\nfun Notes() { Note() }\n\n@Composable\nfun Note() {}\n",
        "app/src/main/java/shop/Data.kt": "package shop\n\n@Entity(\n    tableName = \"notes\"\n)\ndata class NoteRow(@PrimaryKey val id: Int)\n\n@Dao\ninterface NoteDao {\n    @Query(\"SELECT * FROM notes WHERE id = :id\")\n    fun one(id: Int): NoteRow\n}\n",
    }, "entry app/src/main/java/shop/MainActivity.kt\nrenders Notes -> Note\nuses one -> NoteRow\nmodel NoteRow"),
    "swiftui: a view behind a link": ({
        "Home.swift": "import SwiftUI\n\nstruct Home: ConnectedView {\n    private func rows() -> some View {\n        NavigationLink(destination: Detail()) { Text(\"x\") }\n    }\n}\n", "Detail.swift": "import SwiftUI\n\nstruct Detail: View {\n    var body: some View { Text(\"x\") }\n}\n",
    }, "renders Home -> Detail"),
    "graphql: a schema, its functions and who asks": ({
        "schema.graphql": "type Query {\n  \"All of them\"\n  orders(first: Int): [Order!]!\n}\n\ntype Mutation {\n  addOrder(\n    total: Int!\n  ): Order\n}\n\ntype Order {\n  id: ID!\n}\n",
        "server.js": "const { ApolloServer } = require('apollo-server');\nconst Mutation = require('./mutation');\nfunction orders() { return []; }\nnew ApolloServer({ resolvers: { Query: { orders }, Mutation } });\n", "mutation.js": "function addOrder() { return 1; }\nmodule.exports = { addOrder };\n",
        "web/queries.ts": "import { gql } from '@apollo/client';\nexport const ORDERS = gql`\n  query All {\n    orders(first: 3) { id }\n  }\n`;\n", "web/List.tsx": "import { useQuery } from '@apollo/client';\nimport { ORDERS } from './queries';\nexport function List() { const { data } = useQuery(ORDERS); return null; }\n",
    }, "route QUERY orders -> orders\nroute MUTATION addOrder -> addOrder\nrequests List -> QUERY orders\nrequests List -> orders"),
    "graphql: code first in python and typescript": ({
        "schema.py": "import strawberry\n\n@strawberry.type\nclass Query:\n    @strawberry.field\n    def all_orders(self) -> int:\n        return 1\n",
        "orders.resolver.ts": "import { Resolver, Query, Mutation } from '@nestjs/graphql';\n@Resolver()\nexport class OrdersResolver {\n  @Query(() => Int, { name: 'total' })\n  countAll() { return 1; }\n  @Mutation(() => Int)\n  clear() { return 1; }\n}\n",
    }, "route QUERY allOrders -> all_orders\nroute QUERY total -> countAll\nroute MUTATION clear -> clear"),
    "trpc: routers inside routers": ({
        "server/root.ts": "import { createTRPCRouter } from './trpc';\nimport { postRouter } from './post';\nexport const appRouter = createTRPCRouter({ post: postRouter });\n", "server/post.ts": "import { createTRPCRouter, publicProcedure } from './trpc';\nexport const postRouter = createTRPCRouter({\n  byId: publicProcedure.input(z.string()).query(({ input }) => find(input)),\n  add: publicProcedure.mutation(() => 1),\n});\nfunction find(id) { return id; }\n",
        "server/trpc.ts": "import { initTRPC } from '@trpc/server';\nconst t = initTRPC.create();\nexport const createTRPCRouter = t.router;\nexport const publicProcedure = t.procedure;\n", "app/Post.tsx": "import { api } from './api';\nexport function Post() { const post = api.post.byId.useQuery('1'); return null; }\n",
    }, "route QUERY post.byId -> byId\nroute MUTATION post.add\nrequests Post -> QUERY post.byId\ncalls byId -> find"),
    "grpc: a service, its server and its client": ({
        "shop.proto": "syntax = \"proto3\";\npackage shop;\nservice Cart {\n  rpc AddItem (Item) returns (Item);\n}\nmessage Item { string id = 1; }\n",
        "server.py": "import shop_pb2_grpc\n\nclass Shop(shop_pb2_grpc.CartServicer):\n    def AddItem(self, request, context):\n        return request\n\ndef serve(server):\n    shop_pb2_grpc.add_CartServicer_to_server(Shop(), server)\n",
        "client.go": "package main\n\nimport pb \"shop/pb\"\n\nfunc add(conn *grpc.ClientConn) {\n\tpb.NewCartClient(conn).AddItem(ctx, &pb.Item{})\n}\n",
    }, "route RPC /shop.Cart/AddItem -> AddItem\nrequests add -> RPC /shop.Cart/AddItem\nrequests add -> AddItem"),
    "openapi: a document names the function that answers": ({
        "openapi.yaml": "openapi: 3.0.0\npaths:\n  /pets/{id}:\n    get:\n      operationId: get_pet\n      responses: {}\n  /health:\n    get:\n      operationId: nobody\n", "pets.py": "def get_pet(id):\n    return id\n",
    }, "route GET /pets/{id} -> get_pet\nroute GET /health"),
    "sequelize: definitions without a variable": ({
        "models/user.js": "module.exports = (sequelize) => {\n  sequelize.define('user', {\n    id: { type: DataTypes.INTEGER },\n  });\n};\n", "models/order.js": "module.exports = (sequelize) => {\n  sequelize.define('order', {\n    total: { type: DataTypes.INTEGER },\n  });\n};\n",
        "setup.js": "function setup(sequelize) {\n  const { user, order } = sequelize.models;\n  order.belongsTo(user);\n}\nmodule.exports = setup;\n", "users.js": "const { models } = require('./db');\nasync function all() { return models.user.findAll(); }\nmodule.exports = { all };\n", "db.js": "module.exports = {};\n",
    }, "model user\nrelates order user\nuses all -> user"),
    "mongoose: a model that is exported at once": ({
        "models/Course.js": "const mongoose = require('mongoose');\nconst CourseSchema = new mongoose.Schema({\n  title: { type: String },\n  camp: { type: mongoose.Schema.ObjectId, ref: 'Camp' }\n});\nmodule.exports = mongoose.model('Course', CourseSchema);\n",
        "models/Camp.js": "const mongoose = require('mongoose');\nconst CampSchema = new mongoose.Schema({ name: String });\nmodule.exports = mongoose.model('Camp', CampSchema);\n", "courses.js": "const Course = require('./models/Course');\nasync function list() { return Course.find({}); }\nmodule.exports = { list };\n",
    }, "model Course\nrelates Course Camp\nuses list -> Course"),
    "drizzle: tables as arguments": ({
        "schema.ts": "import { pgTable, serial } from 'drizzle-orm/pg-core';\nexport const users = pgTable('users', { id: serial('id') }, (t) => ({ byId: index('x').on(t.id) }));\n", "store.ts": "import { users } from './schema';\nexport async function all() { return db.select().from(users); }\n",
    }, "model users\nuses all -> users"),
    "rabbitmq: a name in a variable": ({
        "send.js": "const amqp = require('amqplib');\nasync function send(channel) {\n  const queue = 'jobs_queue';\n  channel.sendToQueue(queue, Buffer.from('x'));\n}\n", "work.js": "const amqp = require('amqplib');\nfunction work(channel) {\n  const queue = 'jobs_queue';\n  channel.consume(queue, run);\n}\nfunction run(msg) {}\n",
        "send.go": "package main\n\nimport amqp \"github.com/rabbitmq/amqp091-go\"\n\nfunc emit(ch *amqp.Channel) {\n\tq, err := ch.QueueDeclare(\n\t\t\"go_jobs\", true, false, false, false, nil)\n\tch.PublishWithContext(ctx, \"\", q.Name, false, false, amqp.Publishing{})\n}\n",
    }, "sends send -> run\nsends emit -> go_jobs"),
    "kafka: a template and a stream": ({
        "Orders.java": "import org.springframework.kafka.core.KafkaTemplate;\npublic class Orders {\n    private KafkaTemplate<Long, String> template;\n    public void add() { template.send(\"new-orders\", 1L, \"x\"); }\n}\n",
        "Stock.java": "import org.springframework.kafka.annotation.KafkaListener;\npublic class Stock {\n    @KafkaListener(topics = \"new-orders\")\n    public void on(String x) {}\n}\n",
    }, "sends add -> new-orders\nsends add -> on"),
    "bullmq: a queue whose name is a constant in another file": ({
        "queue.ts": "import { Queue } from 'bullmq';\nexport const QUEUES = { mail: 'mail-jobs' };\nexport const mailQueue = new Queue(QUEUES.mail, {});\n", "add.ts": "import { mailQueue } from './queue';\nexport async function welcome() { await mailQueue.add(JOBS.welcome, { id: 1 }); }\n",
        "worker.ts": "import { Worker } from 'bullmq';\nimport { QUEUES } from './queue';\nexport function start() { return new Worker(QUEUES.mail, handle); }\nfunction handle(job) {}\n",
    }, "sends welcome -> mail-jobs\nsends welcome -> handle"),
    "websocket: a script inside a page": ({
        "go.mod": "module chat\n", "main.go": "package main\n\nimport \"net/http\"\n\nfunc main() {\n\thttp.HandleFunc(\"/ws\", serve)\n\thttp.ListenAndServe(\":8080\", nil)\n}\n\nfunc serve(w http.ResponseWriter, r *http.Request) {}\n", "home.html": "<html>\n<script>\nfunction open() {\n  const c = new WebSocket(\"ws://\" + document.location.host + \"/ws\");\n}\n</script>\n</html>\n",
    }, "requests open -> GET /ws\nrequests open -> serve"),
    "helm: values and named templates": ({
        "chart/Chart.yaml": "name: shop\n", "chart/values.yaml": "image:\n  tag: \"1\"\n", "chart/templates/_helpers.tpl": "{{- define \"shop.name\" -}}\nshop\n{{- end }}\n",
        "chart/templates/web.yaml": "{{- if .Values.image }}\napiVersion: v1\nkind: Service\nmetadata:\n  name: {{ include \"shop.name\" . }}\n  labels:\n{{ toYaml .Values.image | indent 4 }}\nspec:\n  image: {{ .Values.image.tag }}\n{{- end }}\n",
    }, "refers chart/templates/web.yaml -> chart/values.yaml\nrefers chart/templates/web.yaml -> chart/templates/_helpers.tpl"),
    "fastify: folders that are loaded": ({
        "src/app.ts": "import autoload from '@fastify/autoload';\nexport default async function app(fastify) {\n  fastify.register(fastifyAutoload, {\n    dir: path.join(here, 'routes'),\n    options: {}\n  });\n}\n", "src/routes/api/orders/index.ts": "export default async function plugin(fastify) {\n  fastify.get('/:id', async () => 1);\n}\n",
    }, "route GET /api/orders/{id}"),
    "hono: a router given to a method": ({
        "server.ts": "import { Hono } from 'hono';\nexport class Server {\n  app: Hono;\n  setup() {\n    const api = this.app.basePath('/v1');\n    this.users(api);\n  }\n  users(api: Hono) {\n    const user = new Hono();\n    user.get('/me', show);\n    api.route('/user', user);\n  }\n}\nfunction show(c) {}\n",
    }, "route GET /v1/user/me -> show"),
    "phoenix: scopes, resources, plugs, schemas and queries": ({
        "lib/shop_web/router.ex": "defmodule ShopWeb.Router do\n  use ShopWeb, :router\n\n  pipeline :api do\n    plug :accepts, [\"json\"]\n    plug ShopWeb.Auth\n  end\n\n  scope \"/api\", ShopWeb do\n    pipe_through :api\n    resources \"/orders\", OrderController, only: [:index, :show] do\n      get \"/lines\", LineController, :index\n    end\n    live \"/board\", BoardLive\n  end\nend\n",
        "lib/shop_web/order_controller.ex": "defmodule ShopWeb.OrderController do\n  use ShopWeb, :controller\n  alias Shop.Orders\n\n  def index(conn, _params), do: json(conn, Orders.list())\n  def show(conn, %{\"id\" => id}) do\n    id |> Orders.get!() |> render_one(conn)\n  end\n  defp render_one(order, conn), do: json(conn, order)\nend\n",
        "lib/shop/orders.ex": "defmodule Shop.Orders do\n  @moduledoc \"Everything about orders.\"\n  import Ecto.Query\n  alias Shop.{Repo, Order}\n\n  @doc \"All of them.\"\n  def list, do: Repo.all(from o in Order)\n  def get!(id) when is_integer(id), do: Repo.get!(Order, id)\n  def get!(id), do: Repo.get!(Order, String.to_integer(id))\nend\n",
        "lib/shop/order.ex": "defmodule Shop.Order do\n  use Ecto.Schema\n  schema \"orders\" do\n    field :total, :integer\n    belongs_to :person, Shop.Person\n  end\nend\n", "lib/shop/person.ex": "defmodule Shop.Person do\n  use Ecto.Schema\n  schema \"people\" do\n    field :name, :string\n  end\nend\n",
        "lib/shop_web/auth.ex": "defmodule ShopWeb.Auth do\n  def init(o), do: o\n  def call(conn, _), do: conn\nend\n",
    }, "route GET /api/orders -> OrderController.index\nroute GET /api/orders/{id} -> show\nnot route DELETE /api/orders/{id}\nroute GET /api/board\nmodel Order\nrelates Order Person\nuses list -> Order\ncalls show -> Orders.get!\ncalls show -> render_one\nguard GET /api/orders <- Auth"),
    "solidity: contracts, modifiers and events": ({
        "IToken.sol": "pragma solidity ^0.8.0;\ninterface IToken {\n    event Moved(address to);\n    function move(address to) external;\n}\n",
        "Token.sol": "pragma solidity ^0.8.0;\nimport {IToken} from \"./IToken.sol\";\n/// @notice Moves things.\ncontract Token is IToken {\n    address private owner;\n    modifier onlyOwner() { _check(); _; }\n    function _check() internal view { require(msg.sender == owner); }\n    function move(address to) external onlyOwner { _move(to); }\n    function _move(address to) internal { emit Moved(to); }\n}\n",
    }, "refers Token -> IToken\ncalls Token.move -> onlyOwner\ncalls Token.move -> _move\ncalls onlyOwner -> _check\nsends _move -> Moved\nimports Token.sol -> IToken.sol"),
    "flow: types in an ordinary script": ({
        "List.js": "// @flow\nimport { Row } from './Row';\ntype Props = { rows: Array<string> };\nclass List extends React.Component<Props> {\n  props: {\n    rows: Array<string>,\n  };\n  render() { return <Row />; }\n}\nexport default List;\n", "Row.js": "export function Row() { return null; }\n",
    }, "renders List -> Row"),
    "a script that only the readme mentions": ({
        "README.md": "# Model\n\n```\npython train.py --size 3\n```\n", "train.py": "import model\nmodel.fit()\n", "model.py": "def fit():\n    return 1\n",
    }, "entry train.py"),
}


def packed(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path, text in files.items():
            z.writestr(f"project/{path}", text)
    return out.getvalue()


@pytest.mark.parametrize("name", CASES)
def test_what_is_found(name):
    files, statements = CASES[name]
    project = Project(packed(files))
    wrong = [ln for ln in statements.splitlines() if not project.holds(ln)]
    assert not wrong, (wrong, sorted({f"{e.method} {e.path} {e.handler_name}" for e in project.routes}), [f"{e.kind} {e.src_file}:{project.called(e.src_symbol)} -> {e.dst_file}:{project.called(e.dst_symbol)} {e.label}" for e in project.out.edges][:60])


def test_nothing_fails_quietly():
    for name, (files, _) in CASES.items():
        for path, pf in Project(packed(files)).parsed.items():
            assert "failed" not in pf.note and "not analysed" not in pf.note, (name, path, pf.note)


def test_every_real_project_names_its_commit_and_can_be_read():
    files = sorted(Path(HERE).glob("*.txt"))
    assert len(files) >= 48
    for f in files:
        head, lines = read(f.stem)
        assert len(head["project"].split("@")[1]) == 40 and head["covers"] and lines, f.name


def test_a_notebook_becomes_a_script():
    raw = json.dumps({"metadata": {"language_info": {"name": "python"}}, "nbformat": 4, "cells": [
        {"cell_type": "markdown", "source": ["# Prices\n", "![x](data:image/png;base64," + "A" * 200 + ")"]},
        {"cell_type": "code", "source": ["%matplotlib inline\n", "import math\n", "files = !ls\n"], "outputs": [{"data": {"image/png": "B" * 5000}}]},
        {"cell_type": "code", "source": "%%bash\necho hello"},
        {"cell_type": "code", "source": ["def area(r):\n", "    return math.pi * r"]}]}).encode()
    script = notebooks.readable(raw).decode()
    assert "# %matplotlib inline" in script and "# # Prices" in script and "AAAA" not in script and "BBBB" not in script and "# echo hello" in script
    compile(script, "notebook", "exec")
    project = Project(packed({"a.ipynb": raw.decode()}))
    assert project.holds("symbol function area  in a.ipynb") and project.parsed["a.ipynb"].language == "python"


def test_other_things_are_not_notebooks():
    assert notebooks.readable(b"{") is None and notebooks.readable(b"[1]") is None and notebooks.readable(b'{"cells": 3}') is None
    assert notebooks.readable(b'{"cells": [1, {"cell_type": "code", "source": null}]}') is not None


def test_support_is_only_claimed_with_a_project_and_a_test():
    from evaluation.framework_table import BUILT_FIRST, FIRST, ROWS, N, P, S
    real, here = {f.stem for f in Path(HERE).glob("*.txt")}, Path(__file__).parent
    for _, name, state, projects, test, what, _missing in ROWS:
        assert state in (S, P, N), name
        if state != S:
            assert not projects, f"{name} has a project, so say how well it does"
            continue
        assert projects and set(projects.split()) <= real and what, name
        file, _, case = test.partition("::")
        source = (here.parent / file).read_text("utf8")
        assert f"def {case}(" in source or any(c.startswith(case) for c in CASES), f"{name}: {test} does not exist"
    assert {p for r in ROWS for p in r[3].split()} == real == set(FIRST) | BUILT_FIRST and not set(FIRST) & BUILT_FIRST

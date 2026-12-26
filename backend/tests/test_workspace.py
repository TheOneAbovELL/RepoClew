"""Several repositories in one project: links that must be found, lookalikes that must not, search and impact across them."""

from __future__ import annotations

import json
import time

import pytest
from conftest import drain, zip_bytes

from repoclew.services import connections, offers_text, workspace

WEB = {
    "package.json": json.dumps({"name": "@acme/web", "private": True, "dependencies": {"@acme/shared": "^1.2.0", "react": "^18.0.0"}}, indent=1),
    "src/config.ts": 'export const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";\n',
    "src/orders.ts": 'import { API } from "./config";\nimport { formatPrice } from "@acme/shared";\n\nexport async function loadOrder(id: string) {\n  const r = await fetch(`${API}/api/orders/${id}`);\n  return r.json();\n}\n\n'
                     'export function label(cents: number) {\n  return formatPrice(cents);\n}\n\nexport async function alive() {\n  return fetch("/health");\n}\n',
    "src/OrderPage.tsx": 'import { loadOrder, label } from "./orders";\n\nexport function OrderPage({ id }: { id: string }) {\n  loadOrder(id);\n  return <p>{label(3)}</p>;\n}\n',
    "src/stock.ts": 'export async function stock(sku: string) {\n  return fetch(`/stock/${sku}/level`);\n}\nexport async function lost() {\n  return fetch("/api/nowhere/at-all");\n}\nexport async function card() {\n  return fetch("https://api.stripe.com/v1/charges");\n}\n',
    "src/types.ts": "export interface Order { id: string }\n",
}
ORDERS = {
    "pyproject.toml": '[project]\nname = "acme-orders"\nversion = "1.0"\ndependencies = ["fastapi", "kafka-python"]\n',
    "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "app.main:app", "--port", "8000"]\n',
    "app/main.py": 'import os\n\nfrom fastapi import FastAPI\nfrom kafka import KafkaProducer\n\nfrom app.store import find_order\n\nDATABASE_URL = os.getenv("DATABASE_URL", "postgresql://shop:hunter2@db:5432/shopdata")\napp = FastAPI()\nproducer = KafkaProducer()\n\n\n'
                   '@app.get("/api/orders/{order_id}")\ndef read_order(order_id: int):\n    return find_order(order_id)\n\n\n@app.post("/api/orders")\ndef place_order(body: dict):\n    producer.send("order-placed", b"x")\n    producer.send("jobs", b"x")\n    return body\n\n\n'
                   '@app.get("/health")\ndef health():\n    return {"ok": True}\n\n\n@app.get("/stock/{sku}/level")\ndef level(sku: str):\n    return 1\n',
    "app/store.py": "from app.models import Shipment\n\n\ndef find_order(order_id):\n    return clean(order_id)\n\n\ndef clean(value):\n    return value\n",
    "app/models.py": 'from sqlalchemy.orm import DeclarativeBase\n\n\nclass Base(DeclarativeBase):\n    pass\n\n\nclass Shipment(Base):\n    __tablename__ = "shipment_parcels"\n    id: int\n\n\nclass User(Base):\n    __tablename__ = "users"\n    id: int\n\n\nclass Order(Base):\n    __tablename__ = "orders"\n    id: int\n',
    "proto/orders.proto": 'syntax = "proto3";\npackage acme.orders.v1;\n\nmessage OrderPlaced {\n  string id = 1;\n  int64 total = 2;\n}\n',
}
GATEWAY = {
    "package.json": json.dumps({"name": "acme-gateway", "dependencies": {"express": "^4", "http-proxy-middleware": "^3"}}),
    "server.js": 'const express = require("express");\nconst axios = require("axios");\nconst { createProxyMiddleware } = require("http-proxy-middleware");\n\nconst app = express();\nconst STOCK = process.env.STOCK_URL || "http://stock:9000";\n'
                 'app.use("/shop", createProxyMiddleware({ target: process.env.ORDERS_URL || "http://orders:8000", pathRewrite: { "^/shop": "/api" } }));\n'
                 'app.get("/health", (req, res) => res.send("ok"));\napp.get("/levels/:sku", async (req, res) => {\n  const r = await axios.get(`${STOCK}/stock/${req.params.sku}/level`);\n  res.json(r.data);\n});\napp.listen(3000);\n',
}
SHARED = {
    "package.json": json.dumps({"name": "@acme/shared", "version": "1.2.3", "main": "src/index.ts"}),
    "src/index.ts": 'export * from "./money";\n',
    "src/money.ts": "function round(cents: number) {\n  return Math.round(cents) / 100;\n}\n\nexport function formatPrice(cents: number) {\n  return round(cents).toFixed(2);\n}\n",
}
WORKER = {
    "requirements.txt": "kafka-python\nsqlalchemy\n",
    "worker/main.py": 'import os\n\nfrom kafka import KafkaConsumer\n\nDATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://worker:pw@db/shopdata")\n\n\ndef ship(message):\n    return message\n\n\ndef run():\n    for message in KafkaConsumer("order-placed"):\n        ship(message)\n\n\ndef other():\n    for message in KafkaConsumer("jobs"):\n        ship(message)\n',
    "worker/models.py": 'from sqlalchemy.orm import DeclarativeBase\n\n\nclass Base(DeclarativeBase):\n    pass\n\n\nclass Parcel(Base):\n    __tablename__ = "shipment_parcels"\n    id: int\n',
    "proto/orders.proto": ORDERS["proto/orders.proto"],
}
INFRA = {
    "docker-compose.yml": "services:\n  orders:\n    build: ../orders\n    ports: [\"8000:8000\"]\n  gateway:\n    build: ../gateway\n    environment:\n      ORDERS_URL: http://orders:8000\n  stock:\n    image: ghcr.io/acme/stock:1\n  missing:\n    build: ../nobody\n  db:\n    image: postgres:16\n",
    "README.md": "# Infrastructure\n\nStarts all parts of the shop on one computer.\n",
}
STOCK = {
    "requirements.txt": "flask\n", ".github/workflows/build.yml": "on: push\njobs:\n  image:\n    runs-on: ubuntu-latest\n    steps:\n      - run: docker build -t ghcr.io/acme/stock:latest .\n      - uses: actions/checkout@v4\n",
    "app.py": 'from flask import Flask\n\napp = Flask(__name__)\n\n\n@app.route("/stock/<sku>/level")\ndef level(sku):\n    return "1"\n\n\n@app.route("/health")\ndef health():\n    return "ok"\n',
    "models.py": 'from sqlalchemy.orm import DeclarativeBase\n\n\nclass Base(DeclarativeBase):\n    pass\n\n\nclass User(Base):\n    __tablename__ = "users"\n    id: int\n',
    "types.py": "class Order:\n    id = 1\n",
    "orders.proto": 'syntax = "proto3";\npackage acme.stock.v1;\n\nmessage OrderPlaced {\n  string id = 1;\n}\n',
}
ALL = {"web": WEB, "orders": ORDERS, "gateway": GATEWAY, "shared": SHARED, "worker": WORKER, "infra": INFRA, "stock": STOCK}


def make(client, repos: dict[str, dict], name: str = "shop", run: bool = True) -> tuple[str, dict[str, str]]:
    pid = client.post("/api/projects", json={"name": name}).json()["id"]
    ids = {}
    for n, files in repos.items():
        r = client.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{n}.zip", zip_bytes(files))}, data={"name": n})
        assert r.status_code == 201, r.text
        ids[n] = r.json()["id"]
    if run:
        drain()
    return pid, ids


def ask(client, pid: str, what: str = "connections", **params) -> dict:
    r = client.get(f"/api/projects/{pid}/{what}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def rows(answer: dict, ids: dict[str, str], kind: str = "") -> set[tuple[str, str, str, str, str]]:
    names = {v: k for k, v in ids.items()}
    return {(names[x["from"]], names[x["to"]], x["kind"], x["title"], x["level"]) for x in answer["links"] if kind in ("", x["kind"])}


@pytest.fixture(scope="module")
def second(new_client):
    """Another account, because one may import only 40 archives in an hour."""
    return new_client("workspace-second@example.com")


@pytest.fixture(scope="module")
def shop(client):
    return make(client, ALL)


@pytest.fixture(scope="module")
def links(client, shop):
    return ask(client, shop[0])


def symbol(client, rid: str, name: str) -> int:
    return next(s["id"] for s in client.get(f"/api/repositories/{rid}/search", params={"q": name, "mode": "symbols"}).json()["symbols"] if s["name"] == name)


# ---- links ---------------------------------------------------------------------------
def test_requests_reach_the_repository_that_answers(links, shop):
    api = rows(links, shop[1], "api")
    assert ("web", "orders", "api", "GET /api/orders/{}", "verified") in api
    x = next(x for x in links["links"] if x["title"] == "GET /api/orders/{}")
    assert (x["source"]["path"], x["source"]["line"], x["source"]["symbol"]["name"]) == ("src/orders.ts", 5, "loadOrder")
    assert (x["target"]["path"], x["target"]["symbol"]["name"]) == ("app/main.py", "read_order") and "fetch(" in x["source"]["text"]


def test_an_address_that_two_repositories_answer_is_only_possible(links, shop):
    found = {r for r in rows(links, shop[1], "api") if r[0] == "web" and r[3] == "GET /stock/{}/level"}
    assert found == {("web", "orders", "api", "GET /stock/{}/level", "possible"), ("web", "stock", "api", "GET /stock/{}/level", "possible")}


def test_a_container_name_settles_which_one_is_meant(links, shop):
    found = {r for r in rows(links, shop[1], "api") if r[0] == "gateway" and "level" in r[3]}
    assert found == {("gateway", "stock", "api", "GET /stock/{}/level", "verified")}


def test_general_addresses_are_never_more_than_possible(links, shop):
    health = {r for r in rows(links, shop[1]) if "/health" in r[3]}
    assert health and {r[4] for r in health} == {"possible"}


def test_a_proxy_connects_the_gateway(links, shop):
    assert ("gateway", "orders", "api", "/shop/…", "strong") in rows(links, shop[1], "api")


def test_requests_without_a_partner_are_listed_and_not_guessed(links, shop):
    lost = {(x["kind"], x["text"]) for x in links["unmatched"]}
    assert ("api", "GET /api/nowhere/at-all") in lost
    assert not any("stripe" in x["text"] or "charges" in x["text"] for x in links["unmatched"]) and not any("charges" in x["title"] for x in links["links"])
    assert any("1 request goes to servers" in x for x in links["limits"])
    assert ("service", "missing") in lost


def test_packages_down_to_the_exported_symbol(links, shop):
    found = rows(links, shop[1], "package")
    assert found == {("web", "shared", "package", "@acme/shared", "verified"), ("web", "shared", "package", "formatPrice from @acme/shared", "verified")}
    x = next(x for x in links["links"] if x["title"].startswith("formatPrice"))
    assert (x["target"]["path"], x["target"]["symbol"]["name"], x["source"]["line"]) == ("src/money.ts", "formatPrice", 2)


def test_events_need_the_same_name_and_kind_of_server(links, shop):
    assert rows(links, shop[1], "event") == {("worker", "orders", "event", "order-placed", "strong"), ("worker", "orders", "event", "jobs", "possible")}


def test_data_needs_the_same_database(links, shop):
    assert rows(links, shop[1], "data") == {("worker", "orders", "data", "shipment_parcels", "strong")}  # users is in orders and in stock


def test_types_need_a_package_or_equal_contents(links, shop):
    found = rows(links, shop[1], "type")
    assert {(frozenset(r[:2]), r[3], r[4]) for r in found} == {(frozenset({"orders", "worker"}), "orders.proto", "verified")}  # not the Order of web, nor OrderPlaced of another package


def test_settings_and_containers(links, shop):
    config, service = rows(links, shop[1], "config"), rows(links, shop[1], "service")
    assert ("gateway", "orders", "config", "ORDERS_URL", "strong") in config and ("gateway", "stock", "config", "STOCK_URL", "verified") in config
    assert service == {("infra", "orders", "service", "orders", "strong"), ("infra", "gateway", "service", "gateway", "strong"), ("infra", "stock", "service", "stock", "verified")}


def test_the_shape_of_the_answer(links, shop):
    assert set(links) == {"repositories", "links", "counts", "unmatched", "limits", "truncated"} and not links["truncated"]
    about = {r["name"]: r for r in links["repositories"]}
    assert {n: about[n]["role"] for n in ALL} == {"web": "interface", "orders": "service", "gateway": "service", "shared": "library", "worker": "service", "infra": "infrastructure", "stock": "service"}
    assert about["orders"]["endpoints"] == 4 and about["orders"]["ready"] and about["orders"]["version"] == 1 and about["orders"]["languages"][0] == "Python"
    for x in links["links"]:
        assert set(x) == {"id", "from", "to", "kind", "title", "level", "why", "source", "target"} and x["why"] and x["from"] != x["to"]
        assert set(x["source"]) == set(x["target"]) == {"path", "line", "text", "symbol"} and x["source"]["path"] and x["target"]["path"]
    assert len({x["id"] for x in links["links"]}) == len(links["links"])
    assert sum(links["counts"].values()) == len(links["links"])
    assert "hunter2" not in json.dumps(links)


def build(client, repos: dict[str, dict]) -> tuple[dict, dict[str, str]]:
    pid, ids = make(client, repos, "small")
    return ask(client, pid), ids


def test_lookalikes_make_no_link(second):
    a = {"requirements.txt": "flask\n", "utils/__init__.py": "def slug(x):\n    return x\n", "main.py": "from utils import slug\nfrom events import bus\n\n\ndef go():\n    bus.emit('order-placed', 1)\n    return slug('a')\n", "models.py": WORKER["worker/models.py"],
         "docker-compose.yml": "services:\n  api:\n    build: .\n    environment:\n      DATABASE_URL: postgresql://a:b@db/first\n  db:\n    image: postgres:16\n    environment:\n      POSTGRES_DB: first\n"}
    b = {"requirements.txt": "django\n", "utils/__init__.py": "def slug(x):\n    return x\n", "main.py": "from events import bus\n\n\ndef handler(x):\n    return x\n\n\nbus.on('order-placed', handler)\n", "models.py": WORKER["worker/models.py"], ".env.example": "APP_URL=http://localhost:3000\nAPI_URL=http://api:8000\n",
         "docker-compose.yml": "services:\n  api:\n    build: .\n    environment:\n      DATABASE_URL: postgresql://a:b@db/second\n  db:\n    image: postgres:16\n"}
    c = {"package.json": json.dumps({"name": "c"}), "index.js": "const express = require('express');\nconst app = express();\napp.get('/x', (q, r) => r.send(''));\napp.listen(3000);\n"}
    out, ids = build(second, {"a": a, "b": b, "c": c})
    assert rows(out, ids) == set()


def test_a_handler_does_not_answer_its_own_request(second):
    gate = {"package.json": json.dumps({"name": "gate"}), "s.js": "const express = require('express');\nconst axios = require('axios');\nconst app = express();\nconst BASE = process.env.ORDERS_URL;\napp.get('/api/orders/:id', async (req, res) => {\n  const r = await axios.get(`${BASE}/api/orders/${req.params.id}`);\n  res.json(r.data);\n});\n"}
    out, ids = build(second, {"gate": gate, "orders": ORDERS})
    assert rows(out, ids, "api") == {("gate", "orders", "api", "GET /api/orders/{}", "strong")}
    page = {"package.json": json.dumps({"name": "page"}), "a.ts": "export const load = () => fetch('/api/orders/5');\n", "s.js": "const express = require('express');\nconst app = express();\napp.get('/api/orders/:id', (q, r) => r.send(''));\n"}
    out, ids = build(second, {"page": page, "orders": ORDERS})
    assert rows(out, ids, "api") == set()  # it answers the request itself


def test_requests_through_a_gateway(second):
    front = {"package.json": json.dumps({"name": "front"}), "a.ts": "export const place = () => fetch('/shop/orders', { method: 'POST' });\n"}
    out, ids = build(second, {"front": front, "gateway": GATEWAY, "orders": ORDERS, "infra": INFRA})
    api = rows(out, ids, "api")
    assert {(a, b) for a, b, _, title, _ in api if title == "POST /shop/orders"} == {("front", "gateway"), ("front", "orders")}
    assert next(x for x in out["links"] if x["title"] == "POST /shop/orders" and x["to"] == ids["orders"])["target"]["symbol"]["name"] == "place_order"


def test_kubernetes_names_a_repository_by_its_image(second):
    k8s = {"deploy/orders.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: orders-app\nspec:\n  template:\n    metadata:\n      labels:\n        app: orders\n    spec:\n      containers:\n        - name: app\n          image: ghcr.io/acme/stock:3\n---\napiVersion: v1\nkind: Service\nmetadata:\n  name: stock-svc\nspec:\n  selector:\n    app: orders\n  ports:\n    - port: 80\n"}
    caller = {"requirements.txt": "httpx\n", "c.py": "import os\n\nimport httpx\n\nSTOCK = os.getenv('STOCK_URL', 'http://stock-svc.default.svc.cluster.local')\n\n\ndef level(sku):\n    return httpx.get(f'{STOCK}/stock/{sku}/level')\n"}
    out, ids = build(second, {"k8s": k8s, "caller": caller, "stock": STOCK, "orders": ORDERS})
    assert ("k8s", "stock", "service", "stock-svc", "verified") in rows(out, ids) and rows(out, ids, "api") == {("caller", "stock", "api", "GET /stock/{sku}/level", "verified")}
    assert ("caller", "stock", "config", "STOCK_URL", "verified") in rows(out, ids)


def test_other_languages_and_brokers(second):
    java = {"pom.xml": "<project><groupId>com.acme</groupId><artifactId>money</artifactId><dependencies><dependency><groupId>x.y</groupId><artifactId>z</artifactId></dependency></dependencies></project>", "src/main/java/com/acme/money/Money.java": "package com.acme.money;\n\npublic class Money {\n  public int cents() { return 1; }\n}\n"}
    java2 = {"pom.xml": "<project><parent><groupId>com.acme</groupId><artifactId>parent</artifactId></parent><artifactId>billing</artifactId><dependencies><dependency><groupId>com.acme</groupId><artifactId>money</artifactId></dependency></dependencies></project>",
             "src/main/java/com/acme/billing/Bill.java": "package com.acme.billing;\n\nimport com.acme.money.Money;\n\npublic class Bill {\n  int total(Money m) { return m.cents(); }\n}\n"}
    golib = {"go.mod": "module github.com/acme/kit\n\ngo 1.22\n", "log/log.go": "package log\n\nfunc Info(x string) string { return x }\n"}
    goapp = {"go.mod": "module github.com/acme/app\n\nrequire github.com/acme/kit v1.0.0\n", "main.go": 'package main\n\nimport "github.com/acme/kit/log"\n\nfunc main() { log.Info("x") }\n', ".github/workflows/ci.yml": "on: push\njobs:\n  a:\n    steps:\n      - uses: acme/kit/.github/actions/setup@v1\n      - run: echo hi\n"}
    sender = {"requirements.txt": "celery\n", "s.py": "from celery import Celery\n\napp = Celery()\n\n\ndef go():\n    app.send_task('mails.tasks.welcome')\n", "schema.graphql": "extend type Product @key(fields: \"id\") {\n  id: ID! @external\n}\n\ntype Page {\n  id: ID!\n}\n"}
    taker = {"requirements.txt": "celery\n", "mails/tasks.py": "from celery import shared_task\n\n\n@shared_task\ndef welcome():\n    return 1\n", "schema.graphql": "type Product @key(fields: \"id\") {\n  id: ID!\n}\n\ntype Page {\n  id: ID!\n}\n"}
    q1 = {"package.json": json.dumps({"name": "q1", "dependencies": {"bullmq": "5"}}), "a.ts": 'import { Queue } from "bullmq";\nconst mails = new Queue("mail-out");\nexport async function send() {\n  await mails.add("job", {});\n}\n'}
    q2 = {"package.json": json.dumps({"name": "q2", "dependencies": {"bullmq": "5"}}), "b.ts": 'import { Worker } from "bullmq";\nnew Worker("mail-out", async (job) => { console.log(job); });\n'}
    out, ids = build(second, {"java": java, "java2": java2, "golib": golib, "goapp": goapp, "sender": sender, "taker": taker, "q1": q1, "q2": q2})
    assert rows(out, ids) == {
        ("java2", "java", "package", "com.acme:money", "verified"), ("java2", "java", "package", "Money from com.acme:money", "verified"), ("goapp", "golib", "package", "github.com/acme/kit", "verified"),
        ("goapp", "golib", "package", "github.com/acme/kit as a whole", "verified"), ("goapp", "golib", "service", "acme/kit", "verified"), ("taker", "sender", "event", "mails.tasks.welcome", "strong"), ("sender", "taker", "type", "Product", "strong"), ("q2", "q1", "event", "mail-out", "strong")}


def test_python_packages_and_whole_imports(client):
    lib = {"pyproject.toml": '[project]\nname = "acme-money"\n', "src/acme_money/__init__.py": "from acme_money.core import to_cents\n", "src/acme_money/core.py": "def to_cents(x):\n    return x * 100\n\n\ndef unused(x):\n    return x\n"}
    user = {"requirements.txt": "acme_money>=1\n", "app.py": "import acme_money\nfrom acme_money import to_cents as cents\n\n\ndef bill(x):\n    return cents(x)\n\n\ndef other(x):\n    return acme_money.core.unused(x)\n"}
    pid, ids = make(client, {"lib": lib, "user": user}, "python")
    out = ask(client, pid)
    assert rows(out, ids) == {("user", "lib", "package", "acme-money", "verified"), ("user", "lib", "package", "to_cents from acme-money", "verified"), ("user", "lib", "package", "acme-money as a whole", "verified")}
    hit = ask(client, pid, "impact", repository=ids["lib"], symbol_id=symbol(client, ids["lib"], "to_cents"))
    assert [i["symbol"]["name"] for i in hit["repositories"][0]["items"]] == ["bill"]
    blind = ask(client, pid, "impact", repository=ids["lib"], symbol_id=symbol(client, ids["lib"], "unused"))
    assert blind["repositories"] == [] and "without showing which part it uses" in blind["unknown"][0]


# ---- impact ----------------------------------------------------------------------------
def test_a_change_reaches_the_other_repositories(client, shop):
    pid, ids = shop
    out = ask(client, pid, "impact", repository=ids["orders"], symbol_id=symbol(client, ids["orders"], "clean"))
    assert out["subject"]["symbol"]["name"] == "clean" and out["inside"] == {"direct": 1, "transitive": 1, "endpoints": 1}
    web = next(r for r in out["repositories"] if r["repository"]["name"] == "web")
    names = {i["symbol"].get("name"): i for i in web["items"]}
    assert {"loadOrder", "OrderPage"} <= set(names)
    way = names["OrderPage"]["through"]
    assert way[0]["repository"] == ids["orders"] and way[-1]["repository"] == ids["web"] and any("sends a request" in s["how"] for s in way)


def test_a_change_to_a_package_reaches_the_function_that_uses_it(client, shop):
    pid, ids = shop
    out = ask(client, pid, "impact", repository=ids["shared"], symbol_id=symbol(client, ids["shared"], "round"))
    assert [r["repository"]["name"] for r in out["repositories"]] == ["web"]
    assert {"label", "OrderPage"} <= {i["symbol"].get("name") for i in out["repositories"][0]["items"]}


def test_impact_of_a_file_and_of_something_unused(client, shop):
    pid, ids = shop
    out = ask(client, pid, "impact", repository=ids["orders"], path="app/main.py")
    assert {"web", "worker", "gateway"} <= {r["repository"]["name"] for r in out["repositories"]} and out["subject"]["path"] == "app/main.py"
    none = ask(client, pid, "impact", repository=ids["web"], symbol_id=symbol(client, ids["web"], "OrderPage"))
    assert none["repositories"] == [] and none["limits"]
    assert client.get(f"/api/projects/{pid}/impact", params={"repository": ids["web"]}).status_code == 422


# ---- search -----------------------------------------------------------------------------
def test_one_ranked_list_for_each_kind(client, shop, links):
    pid, ids = shop
    out = ask(client, pid, "search", q="formatPrice")
    top = next(g for g in out["groups"] if g["kind"] == "symbol")["items"][0]
    assert (top["repository"]["name"], top["title"], top["across"]) == ("shared", "formatPrice", 1) and out["searched"] == 7 and out["waiting"] == []
    text = next(g for g in out["groups"] if g["kind"] == "text")
    assert {i["repository"]["name"] for i in text["items"]} == {"web", "shared"}
    expected = {"endpoint": ("/api/orders", "orders"), "data": ("shipment_parcels", "orders"), "event": ("order-placed", "orders"), "setting": ("ORDERS_URL", "gateway"), "package": ("@acme/shared", "shared"), "file": ("money.ts", "shared")}
    for kind, (q, where) in expected.items():
        groups = ask(client, pid, "search", q=q, kind=kind)["groups"]
        assert [g["kind"] for g in groups] == [kind] and where in {i["repository"]["name"] for i in groups[0]["items"]}, kind
    assert ask(client, pid, "search", q="formatPrice", repository=ids["orders"])["groups"] == []
    assert [i["title"] for i in ask(client, pid, "search", q="GET /api/orders", kind="endpoint")["groups"][0]["items"]] == ["GET /api/orders/{order_id}"]
    assert ask(client, pid, "search", q="%_%")["groups"] == []


# ---- who may see it, and what changes ------------------------------------------------------
def test_strangers_and_other_projects_get_404(client, new_client, shop):
    pid, ids = shop
    other = new_client("workspace-stranger@example.com")
    for what, params in (("connections", {}), ("search", {"q": "x"}), ("impact", {"repository": ids["web"], "path": "src"})):
        assert other.get(f"/api/projects/{pid}/{what}", params=params).status_code == 404
    second = client.post("/api/projects", json={"name": "second"}).json()["id"]
    assert client.get(f"/api/projects/{second}/impact", params={"repository": ids["web"], "path": "src"}).status_code == 404
    assert client.get(f"/api/projects/{second}/search", params={"repository": ids["web"], "q": "x"}).status_code == 404
    mine = other.post("/api/projects", json={"name": "mine"}).json()["id"]
    assert other.get(f"/api/projects/{mine}/impact", params={"repository": ids["web"], "path": "src"}).status_code == 404
    assert ask(client, second) == {"repositories": [], "links": [], "counts": {}, "unmatched": [], "limits": ["Connections need at least two repositories that have finished indexing."], "truncated": False}


def test_new_versions_waiting_and_deleted_repositories(client):
    pid, ids = make(client, {"web": WEB, "orders": ORDERS, "shared": SHARED}, "changing")
    before = {x["title"]: x["id"] for x in ask(client, pid)["links"]}
    moved = WEB | {"src/orders.ts": "// a new first line\n" + WEB["src/orders.ts"]}
    assert client.post(f"/api/repositories/{ids['web']}/update", files={"file": ("w.zip", zip_bytes(moved))}).status_code in (200, 201, 202)
    drain()
    now = ask(client, pid)
    assert {x["title"]: x["id"] for x in now["links"]} == before
    assert next(x for x in now["links"] if x["title"] == "GET /api/orders/{}")["source"]["line"] == 6
    without = {k: v for k, v in WEB.items() if k not in ("src/orders.ts", "src/OrderPage.tsx")}
    client.post(f"/api/repositories/{ids['web']}/update", files={"file": ("w.zip", zip_bytes(without))})
    drain()
    assert "GET /api/orders/{}" not in {x["title"] for x in ask(client, pid)["links"]}
    late = client.post(f"/api/projects/{pid}/repositories/upload", files={"file": ("s.zip", zip_bytes(STOCK))}, data={"name": "late"}).json()["id"]
    waiting = ask(client, pid)
    assert next(r for r in waiting["repositories"] if r["id"] == late)["ready"] is False and "late" in waiting["limits"][0] and waiting["links"]
    assert ask(client, pid, "search", q="level")["waiting"] == ["late"]
    assert client.get(f"/api/projects/{pid}/impact", params={"repository": late, "path": "app.py"}).status_code == 404
    drain()
    assert client.delete(f"/api/repositories/{ids['shared']}").status_code == 204
    left = ask(client, pid)
    assert ids["shared"] not in json.dumps(left) and len(left["repositories"]) == 3


def test_versions_without_a_summary_get_one(client, shop, monkeypatch):
    from repoclew.services import offers
    from repoclew.storage import get_storage

    pid, ids = make(client, {"web": WEB, "orders": ORDERS}, "older")
    for rid in ids.values():
        version = client.get(f"/api/repositories/{rid}/versions").json()[0]["id"]
        stored = offers.of(rid, version, time.monotonic())
        get_storage().delete(offers.key(rid, version))
        offers._known._items.clear()
        assert offers.of(rid, version, time.monotonic() + 20) == stored


# ---- hostile and large input ------------------------------------------------------------------
def test_hostile_names_do_no_harm(client):
    evil = {"package.json": json.dumps({"name": "../../etc<script>", "dependencies": {"__proto__": "1", "constructor": "file:../../x", "a" * 5000: "1"}, "proxy": 7, "repository": [1]}),
            "docker-compose.yml": "services:\n  '../../x':\n    build: ../../../../..\n    image: '${A:-b}'\n    environment: [\"A_URL=http://\", \"B_URL=http://a@b@c:99999999/\"]\n  y:\n    build: /etc\n",
            "nginx.conf": "upstream {" * 500 + "location / { proxy_pass http://$host; }\n" * 50, "pom.xml": "<dependency>" * 5000, ".gitmodules": "\n" * 20_000 + "url = ../x\n",
            "go.mod": "module \n", "api.js": "fetch('/'+x); fetch('/{}/{}/{}'); fetch('//');\nfetch(`${a}/${b}`);\n"}
    pid, _ = make(client, {"evil": evil, "evil2": evil, "orders": ORDERS}, "hostile")
    out = ask(client, pid)
    assert {x["level"] for x in out["links"] if "orders" in x["why"]} <= {"possible"}


def test_many_requests_and_routes_are_compared_quickly():
    def repo(n: int) -> connections.Repo:
        offer = {k: [] for k in ("endpoints", "requests", "packages", "events", "tables", "databases", "settings", "services", "proxies", "types", "schemas", "images", "uses", "slugs", "ports", "brokers", "java", "cut")} | {"imports": {}, "front": "a.py"}
        offer["endpoints"] = [{"method": "GET", "route": f"/api/r{n}thing{i}/{{id}}", "path": "a.py", "line": i + 1, "id": None, "page": False, "confidence": 1.0, "doubt": "", "nocase": False} for i in range(3000)]
        offer["requests"] = [{"method": "GET", "route": f"/api/r{(n + 1) % 10}thing{i}/{{}}", "path": "b.ts", "line": i + 1, "id": None, "url": None, "base": None, "unknown": False, "own": False} for i in range(3000)]
        return connections.Repo(str(n), f"r{n}", offer)

    begin = time.perf_counter()
    out = connections.connect([repo(n) for n in range(10)])
    assert len(out["links"]) == connections.MAX_LINKS and out["truncated"]
    assert time.perf_counter() - begin < 10


@pytest.mark.parametrize("text,expected", [
    ('"https://user:pw@orders.acme.com:8443/v1/"', {"host": "orders.acme.com", "port": 8443, "path": "/v1"}), ("${ORDERS_URL:-http://orders:8000}", {"host": "orders", "port": 8000, "path": ""}), ("nothing", None), ("http://a/b/${id}/c", {"host": "a", "port": 80, "path": "/b"})])
def test_addresses(text, expected):
    assert offers_text.address(text) == expected


@pytest.mark.parametrize("path,text,expected", [
    ("vite.config.ts", 'export default { server: { proxy: { "/api": "http://localhost:8000", "/ws": { target: "http://chat:1", changeOrigin: true } } } }', [("/api", "localhost"), ("/ws", "chat")]),
    ("next.config.js", 'rewrites: () => [{ source: "/api/:path*", destination: "http://orders:8000/v1/:path*" }]', [("/api", "orders")]),
    ("nginx.conf", "upstream back { server orders:8000; }\nserver { location /api/ { proxy_pass http://back/; } }", [("/api", "orders")]),
    ("application.yml", "routes:\n  - id: a\n    uri: lb://orders\n    predicates:\n      - Path=/orders/**\n", [("/orders", "orders")])])
def test_proxies(path, text, expected):
    assert [(p["prefix"], p["url"]["host"]) for p in offers_text.proxies(path, text)] == expected


def test_words_that_say_nothing():
    assert all(connections.general(r) for r in ("/", "/health", "/api/v1/login", "/{id}", "/api")) and not connections.general("/api/orders/{id}")
    assert workspace._worst("verified", "possible") == "possible"


# ---- a lesson about the whole system ---------------------------------------------------------------
@pytest.mark.parametrize("level", ["beginner", "learner", "intermediate", "advanced", "deep"])
def test_a_lesson_about_the_whole_system(client, shop, level):
    pid, ids = shop
    d = ask(client, pid, "lesson", level=level)
    chapters = {c["key"]: c for c in d["chapters"]}
    assert list(chapters) == ["purpose", "talk", "request", "dependencies", "change"]
    for c in d["chapters"]:
        assert c["points"] and set(c["focus"]) <= set(ids.values())
        for x in [*c["points"], *c["journey"], *([c["check"]] if c["check"] else [])]:
            assert not x["path"] or client.get(f"/api/repositories/{x['repository']}/file", params={"path": x["path"]}).json()["lines"] >= x["line"], x
        for j in c["journey"]:
            assert {j["from"], j["to"]} <= set(ids.values())
    assert len({c["question"] for c in d["chapters"]}) == 5


def test_a_request_is_followed_through_the_repositories(client, shop):
    pid, ids = shop
    c = next(c for c in ask(client, pid, "lesson")["chapters"] if c["key"] == "request")
    way = [(j["from"], j["to"]) for j in c["journey"]]
    assert way[0] == (ids["web"], ids["orders"]), c
    said = " ".join(p["text"] for p in c["points"])
    assert all(name in said for name in ("loadOrder", "GET /api/orders/{…}", "read_order", "find_order"))
    assert c["check"]["options"][c["check"]["answer"]] == "orders"


def test_a_request_goes_on_through_a_service_and_an_event(second):
    web = {"package.json": '{"name": "w"}', "a.ts": "export async function buy(id: string) {\n  return fetch(`/api/purchases/${id}/confirm`, { method: 'POST' });\n}\n"}
    first = {"requirements.txt": "fastapi\nkafka-python\n", "main.py": 'from fastapi import FastAPI\nfrom kafka import KafkaProducer\n\napp = FastAPI()\nproducer = KafkaProducer()\n\n\n@app.post("/api/purchases/{id}/confirm")\ndef confirm(id: int):\n    """Confirms a purchase."""\n    tell(id)\n    return id\n\n\ndef tell(id):\n    producer.send("purchase-confirmed", b"x")\n'}
    then = {"requirements.txt": "kafka-python\n", "main.py": 'from kafka import KafkaConsumer\n\n\ndef pack(m):\n    """Packs a parcel."""\n    return m\n\n\ndef run():\n    for m in KafkaConsumer("purchase-confirmed"):\n        pack(m)\n'}
    pid, ids = make(second, {"web": web, "purchases": first, "parcels": then}, "chain")
    c = next(c for c in ask(second, pid, "lesson")["chapters"] if c["key"] == "request")
    assert [(j["from"], j["to"]) for j in c["journey"]] == [(ids["web"], ids["purchases"]), (ids["purchases"], ids["parcels"])]
    assert c["journey"][1]["certainty"] == "inferred", "an event is never proven"
    later = next(c for c in ask(second, pid, "lesson")["chapters"] if c["key"] == "dependencies")["points"]
    assert not any("When parcels is not running" in p["text"] or "When purchases is not running, a part of parcels" in p["text"] for p in later)


def test_a_lesson_needs_two_repositories_and_its_owner(client, new_client, shop):
    alone, _ = make(client, {"one": STOCK}, "alone")
    assert ask(client, alone, "lesson")["chapters"] == []
    assert client.get(f"/api/projects/{shop[0]}/lesson", params={"level": "nobody"}).status_code == 422
    assert new_client("lesson-stranger@example.com").get(f"/api/projects/{shop[0]}/lesson").status_code == 404


# ---- helpers, gRPC, C# and PHP packages -------------------------------------------------------------
def test_requests_through_a_shared_helper_reach_the_other_repository(second):
    web = {"package.json": '{"name": "w"}', "src/http.ts": 'const BASE = import.meta.env.VITE_API ?? "";\nasync function call(method: string, path: string) {\n  const res = await fetch(`${BASE}/api${path}`, { method });\n  return res.json();\n}\nexport const load = (path: string) => call("GET", path);\n', "src/lamps.ts": 'import { load } from "./http";\nexport const lamps = (room: string) => load(`/lamps/${room}/state`);\n'}
    server = {"requirements.txt": "fastapi\n", "main.py": 'from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get("/api/lamps/{room}/state")\ndef state(room: str):\n    return room\n'}
    pid, ids = make(second, {"web": web, "home": server}, "helper")
    answer = ask(second, pid)
    assert rows(answer, ids, "api") == {("web", "home", "api", "GET /api/lamps/{}/state", "strong")}, answer
    assert answer["links"][0]["source"]["symbol"]["name"] == "lamps"


PROTO = 'syntax = "proto3";\npackage acme.stock.v1;\nservice Stock {\n  rpc Level (Ask) returns (Answer);\n}\nmessage Ask { string sku = 1; }\nmessage Answer { int32 left = 1; }\n'


def test_grpc_clients_find_the_service(second):
    serves = {"go.mod": "module github.com/acme/stock\n", "proto/stock.proto": PROTO, "main.go": 'package main\n\nimport (\n\t"google.golang.org/grpc"\n\tpb "github.com/acme/stock/gen/stockpb"\n)\n\ntype server struct{ pb.UnimplementedStockServer }\n\nfunc main() {\n\ts := grpc.NewServer()\n\tpb.RegisterStockServer(s, &server{})\n}\n'}
    python = {"requirements.txt": "grpcio\n", "protos/stock.proto": PROTO, "shop.py": "import grpc\nimport stock_pb2_grpc\n\n\ndef level(sku):\n    channel = grpc.insecure_channel(\"stock:50051\")\n    stub = stock_pb2_grpc.StockStub(channel)\n    return stub.Level(sku)\n"}
    csharp = {"Web.csproj": '<Project><ItemGroup><PackageReference Include="Grpc.Net.Client" Version="2" /></ItemGroup></Project>', "Shop.cs": "using Grpc.Net.Client;\nusing Acme.Stock.V1;\nnamespace Web;\npublic class Shop {\n  public object Level(GrpcChannel channel) {\n    var client = new Stock.StockClient(channel);\n    return client.Level(new Ask());\n  }\n}\n"}
    other = {"requirements.txt": "grpcio\n", "a.py": "import grpc\nfrom elsewhere_pb2_grpc import WeatherStub\n\n\ndef rain(channel):\n    return WeatherStub(channel)\n"}
    pid, ids = make(second, {"stock": serves, "shop": python, "web": csharp, "weather": other}, "rpc")
    answer = ask(second, pid)
    assert rows(answer, ids, "api") == {("shop", "stock", "api", "gRPC Stock", "verified"), ("web", "stock", "api", "gRPC Stock", "strong")}, answer
    x = next(x for x in answer["links"] if x["title"] == "gRPC Stock" and x["from"] == ids["shop"])
    assert x["source"]["symbol"]["name"] == "level" and (x["target"]["path"], x["target"]["line"]) == ("main.go", 12)


def test_csharp_and_php_packages(second):
    tools = {"src/Acme.Tools.csproj": "<Project><PropertyGroup><PackageId>Acme.Tools</PackageId></PropertyGroup></Project>", "src/Money.cs": "namespace Acme.Tools.Money;\npublic static class Price { public static string Show(int x) => \"\"; }\n"}
    shop = {"Shop.csproj": '<Project><ItemGroup><PackageReference Include="Acme.Tools" Version="1.0" /></ItemGroup></Project>', "Cart.cs": "using System;\nusing Acme.Tools.Money;\nusing Acme.Other;\nnamespace Shop;\npublic class Cart { public string Sum() => Price.Show(3); }\n"}
    library = {"composer.json": '{"name": "acme/mail", "autoload": {"psr-4": {"Acme\\\\Mail\\\\": "src/"}}}', "src/Sender.php": "<?php\nnamespace Acme\\Mail;\nclass Sender { public function send() {} }\n"}
    site = {"composer.json": '{"name": "acme/site", "require": {"acme/mail": "^1.0", "php": ">=8"}}', "app/Order.php": "<?php\nnamespace Site;\nuse Acme\\Mail\\{Sender, Missing};\nuse Other\\Mail\\Sender as S;\nclass Order { public function done() { (new Sender())->send(); } }\n"}
    pid, ids = make(second, {"tools": tools, "shop": shop, "mail": library, "site": site}, "packages")
    answer = ask(second, pid)
    assert rows(answer, ids, "package") == {("shop", "tools", "package", "Acme.Tools", "verified"), ("shop", "tools", "package", "Acme.Tools.Money from Acme.Tools", "verified"), ("site", "mail", "package", "acme/mail", "verified"), ("site", "mail", "package", "Sender from acme/mail", "verified")}, answer
    x = next(x for x in answer["links"] if x["title"].startswith("Sender"))
    assert (x["target"]["path"], x["target"]["symbol"]["name"], x["source"]["line"]) == ("src/Sender.php", "Sender", 3)

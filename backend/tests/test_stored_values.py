"""Values that reach stored data through object mappers, settings, and tests, on rows that the index makes itself."""

from __future__ import annotations

import pytest
from conftest import import_zip

ORM = {
    "shop/models.py": "from django.db import models\n\nclass Order(models.Model):\n    total = models.IntegerField()\n    status = models.CharField(max_length=20)\n",
    "shop/views.py": "from django.http import JsonResponse\nfrom .models import Order\n\ndef place(request):\n    order = Order.objects.create(total=int(request.POST['total']), status='new')\n    return JsonResponse({'id': order.pk})\n\ndef place_long(request):\n    order = Order.objects.create(\n        status='new',\n        total=int(\n            request.POST['total']\n        ),\n    )\n    return JsonResponse({'id': order.pk})\n\ndef change(request, pk):\n    order = Order.objects.get(pk=pk)\n    order.total = request.POST['total']\n    order.save()\n    return JsonResponse({})\n\ndef names(request):\n    return JsonResponse({'n': type(Order).__name__, 'q': request.GET['q']})\n",
    "shop/urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('a', views.place), path('b', views.place_long), path('d/<int:pk>', views.change), path('n', views.names)]\n",
    "alch/app.py": "from fastapi import FastAPI\nfrom sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\n\napp = FastAPI()\n\nclass Base(DeclarativeBase):\n    pass\n\nclass Item(Base):\n    __tablename__ = 'items'\n    id: Mapped[int] = mapped_column(primary_key=True)\n    name: Mapped[str]\n\n@app.post('/inline')\ndef inline(name: str, session):\n    session.add(\n        Item(\n            name=name.strip(),\n        )\n    )\n    return 1\n",
    "app/Models/Post.php": "<?php\nnamespace App\\Models;\nuse Illuminate\\Database\\Eloquent\\Model;\nclass Post extends Model { protected $fillable = ['title']; }\n",
    "app/Http/PostController.php": "<?php\nnamespace App\\Http;\nuse App\\Models\\Post;\nclass PostController {\n  public function store($request) {\n    $title = trim($request->input('title'));\n    $post = Post::create([\n      'title' => $title,\n    ]);\n    return $post;\n  }\n}\n",
    "app/models/user.rb": "class User < ApplicationRecord\n  validates :name, presence: true\nend\n",
    "app/controllers/users_controller.rb": "class UsersController < ApplicationController\n  def create\n    user = User.create!(name: params[:name].strip)\n    render json: user\n  end\nend\n",
    "src/Pet.java": "package x;\nimport jakarta.persistence.*;\n@Entity\npublic class Pet { @Id Integer id; String name; public void setName(String n) { this.name = n; } }\n",
    "src/PetRepository.java": "package x;\nimport org.springframework.data.jpa.repository.JpaRepository;\npublic interface PetRepository extends JpaRepository<Pet, Integer> { }\n",
    "src/PetController.java": "package x;\nimport org.springframework.web.bind.annotation.*;\n@RestController\npublic class PetController {\n  private final PetRepository pets;\n  PetController(PetRepository pets) { this.pets = pets; }\n  @PostMapping(\"/pets\")\n  public Pet add(@RequestParam String name) {\n    Pet pet = new Pet();\n    pet.setName(name);\n    return pets\n      .save(pet);\n  }\n}\n",
    "prisma/schema.prisma": "model Note {\n  id Int @id\n  text String\n}\n",
    "api/notes.ts": "import express from 'express';\nimport { PrismaClient } from '@prisma/client';\nconst prisma = new PrismaClient();\nconst app = express();\napp.post('/notes', addNote);\nasync function addNote(req, res) {\n  const text = String(req.body.text);\n  const note = await prisma.note.create({\n    data: {\n      text,\n    },\n  });\n  res.json(note);\n}\n",
}


@pytest.fixture(scope="module")
def orm(client):
    return f"/api/repositories/{import_zip(client, ORM, 'orm')['id']}"


@pytest.mark.parametrize(("path", "line", "name", "arrives"), [
    ("shop/views.py", 4, "request", 5), ("shop/views.py", 8, "request", 11), ("shop/views.py", 17, "request", 20), ("alch/app.py", 15, "name", 17), ("app/Http/PostController.php", 5, "$request", 7),
    ("app/controllers/users_controller.rb", 3, "params", 3), ("src/PetController.java", 8, "name", 12), ("api/notes.ts", 6, "req", 8)])
def test_a_value_reaches_stored_data_through_a_mapper(client, orm, path, line, name, arrives):
    r = client.get(f"{orm}/trace", params={"path": path, "line": line, "name": name}).json()
    assert [n["line"] for n in r["nodes"] if n["sink"] == "database"] == [arrives]


def test_a_value_that_is_not_stored_does_not_reach_it(client, orm):
    r = client.get(f"{orm}/trace", params={"path": "shop/views.py", "line": 23, "name": "request"}).json()
    assert r["supported"] and not any(n["sink"] == "database" for n in r["nodes"])


def test_a_mapped_value_is_no_alarm(client, orm):
    paths = client.get(f"{orm}/reach").json()["paths"]
    stored = [p for p in paths if p["sink"]["kind"] == "database" and p["sink"]["path"] == "shop/views.py"]
    assert stored and all(p["verdict"] != "part of the text" for p in stored) and any(p["safe"] for p in stored)


def symbol(client, base: str, name: str) -> int:
    return next(s["id"] for s in client.get(f"{base}/search", params={"q": name, "mode": "symbols"}).json()["symbols"] if s["name"] == name)


def test_who_reads_and_writes_a_model_is_said(client, orm):
    r = client.get(f"{orm}/impact/{symbol(client, orm, 'Order')}").json()
    why = {i["symbol"].get("name"): i["why"] for x in r["levels"] for i in x["items"]}
    assert why["place"].startswith("Writes this stored data") and why["change"].startswith("Reads and writes this stored data")
    assert not any("Mentions the type" in w for n, w in why.items() if n in ("place", "place_long", "change"))


CONFIGURED = {
    ".env.example": "PAYMENT_KEY=abc\n",
    "app/pay.py": "import os\n\n\ndef key():\n    return os.environ[\"PAYMENT_KEY\"]\n\n\ndef secret():\n    return os.environ[\"HIDDEN\"]\n\n\ndef charge(amount):\n    return send(key(), amount)\n\n\ndef send(k, amount):\n    return k\n",
    "tests/test_pay.py": "from app.pay import charge\n\n\ndef test_charge():\n    assert charge(1)\n",
}


@pytest.fixture(scope="module")
def pay(client):
    return f"/api/repositories/{import_zip(client, CONFIGURED, 'configured')['id']}"


def test_settings_and_tests_are_part_of_an_impact(client, pay):
    r = client.get(f"{pay}/impact/{symbol(client, pay, 'key')}").json()
    assert ("PAYMENT_KEY", ".env.example") in {(c["name"], c["path"]) for c in r["configuration"]} and any("setting" in x for x in r["risk"]["reasons"])
    assert r["test_links"] == [] and r["tests"] == ["tests/test_pay.py"] and any("only through other functions" in x for x in r["risk"]["reasons"])
    r = client.get(f"{pay}/impact/{symbol(client, pay, 'charge')}").json()
    assert [(t["symbol"]["name"], t["how"]) for t in r["test_links"]] == [("test_charge", "direct")]
    r = client.get(f"{pay}/impact", params={"path": ".env.example"}).json()
    assert "key" in {i["symbol"].get("name") for x in r["levels"] for i in x["items"]}


def test_a_function_lists_the_settings_it_reads(client, pay):
    r = client.get(f"{pay}/behaviour/{symbol(client, pay, 'charge')}").json()
    assert [(x["name"], x["path"], x["described"], [t["name"] for t in x["through"]]) for x in r["settings"]] == [("PAYMENT_KEY", ".env.example", True, ["key"])]
    assert [(t["name"], t["how"]) for t in r["tests"]] == [("test_charge", "direct")]


def test_a_value_from_the_environment_names_its_place(client, pay):
    r = client.get(f"{pay}/trace", params={"path": "app/pay.py", "line": 13, "name": "amount", "direction": "backward"}).json()
    assert r["supported"]
    r = client.get(f"{pay}/trace", params={"path": "app/pay.py", "line": 17, "name": "k", "direction": "backward"}).json()
    found = [n for n in r["nodes"] if n.get("defined")]
    assert [(d["path"], d["line"]) for n in found for d in n["defined"]] == [(".env.example", 1)]


def test_the_start_carries_symbols_and_stages(client):
    repo = import_zip(client, {"main.py": "from fastapi import FastAPI\n\nfrom store import connect\n\napp = FastAPI()\n\n\n@app.on_event(\"startup\")\ndef prepare():\n    connect()\n", "store.py": "def connect():\n    \"\"\"Open the database.\"\"\"\n    return 1\n"}, "starts")
    r = client.get(f"/api/repositories/{repo['id']}/lifecycle").json()
    steps = [s for x in r["starts"] for s in x["steps"]]
    assert all(s["path"] and s["line"] for s in steps) and any(s["symbol"].get("name") == "prepare" and s["symbol"]["id"] for s in steps)


def test_structure_and_titled_tests_are_told_from_calls(client):
    base = f"/api/repositories/{import_zip(client, {'src/A.java': 'package x;\nclass Engine { int power; }\nclass Car {\n  private final Engine engine;\n  java.util.List<Wheel> wheels;\n}\nclass Wheel { }\n', 'math.js': 'function add(a, b) { return a + b }\nmodule.exports = { add }\n', 'math.test.js': "const { add } = require('./math');\ntest('adds two', () => { expect(add(1, 2)).toBe(3) });\n"}, 'parts')['id']}"
    car = client.get(f"{base}/behaviour/{symbol(client, base, 'Car')}").json()
    assert [(f["name"], f["type"], f.get("access")) for f in car["fields"]] == [("engine", "Engine", "private"), ("wheels", "java.util.List<Wheel>", None)]
    assert [(p["field"], p["symbol"]["name"]) for p in car["composition"]] == [("engine", "Engine"), ("wheels", "Wheel")]
    engine = client.get(f"{base}/impact/{symbol(client, base, 'Engine')}").json()
    assert ["structure, not a call" in i["why"] for x in engine["levels"] for i in x["items"] if i["symbol"].get("name") == "Car"] == [True]
    add = client.get(f"{base}/impact/{symbol(client, base, 'add')}").json()
    hit = next(i for x in add["levels"] for i in x["items"] if i["symbol"].get("name") == "adds two")
    assert hit["symbol"]["callback"] == "test" and hit["why"].startswith("This test checks it")

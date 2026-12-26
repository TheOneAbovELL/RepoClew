"""Technologies: only what files prove, explained for five levels, and nothing about names that are not known."""

from __future__ import annotations

import json
import re

import pytest
from conftest import import_zip

from repoclew.intel.technologies import LEVELS, TECHNOLOGIES, by_image, by_package, in_address
from repoclew.services.technologies import manifest

KEYS = {"docs", "id", "name", "kind", "what", "analogy", "why", "role", "without", "files", "main", "where", "works_with", "concepts", "certainty"}
KINDS = {"language", "framework", "library", "database", "service", "tool", "platform"}


def read(client, rid: str, level: str = "beginner") -> tuple[dict, list[str]]:
    r = client.get(f"/api/repositories/{rid}/technologies", params={"level": level})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["technologies"]}, r.json()["unknown"]


def lines_of(client, rid: str) -> dict[str, int]:
    return {f["path"]: f["lines"] for f in client.get(f"/api/repositories/{rid}/tree").json()["files"]}


# ---- the knowledge ---------------------------------------------------------------------
def test_every_entry_is_complete():
    assert len(TECHNOLOGIES) >= 120
    names = [n for t in TECHNOLOGIES.values() for n in t.names]
    assert len(names) == len(set(names))  # one package belongs to one entry
    for t in TECHNOLOGIES.values():
        assert t.kind in KINDS and 1 <= len(t.concepts) <= 4, t.id
        assert all((t.plain, t.exact, t.why, t.without, t.limits, t.fails)) and t.plain != t.exact, t.id
        assert "!" not in t.plain + t.why + t.without + t.limits, t.id


@pytest.mark.parametrize(("eco", "name", "expected"), [("py", "flask_sqlalchemy", "sqlalchemy"), ("jvm", "org.springframework.boot:spring-boot-starter-data-jpa", "spring-data"), ("js", "react-dom/client", "react"), ("js", "reactive", None),
                                                       ("rs", "tokio::sync", "tokio"), ("php", "Illuminate\\Http\\Request", "laravel"), ("js", "flask", None), ("go", "go.mongodb.org/mongo-driver/v2/bson", None), ("go", "go.mongodb.org/mongo-driver/v2/mongo", "mongodb")])
def test_a_package_is_recognised_in_its_own_ecosystem(eco, name, expected):
    t = by_package(eco, name)
    assert (t.id if t else None) == expected


def test_images_and_addresses():
    assert by_image("docker.io/library/postgres:16-alpine").id == "postgresql" and by_image("mycompany/shop:1") is None
    assert in_address("url = postgresql+asyncpg://u@h/db") == "postgresql" and in_address("see http://sqlite.org") == ""


def test_manifest_lines():
    assert manifest("requirements.txt", "# flask\nredis>=5\n") == ("py", [("redis", 2)], "")
    eco, found, _ = manifest("pom.xml", "<project>\n<dependency>\n<groupId>org.junit.jupiter</groupId>\n<artifactId>junit-jupiter</artifactId>\n</dependency>\n</project>")
    assert (eco, found) == ("jvm", [("org.junit.jupiter:junit-jupiter", 4)])


# ---- the sample --------------------------------------------------------------------------
def test_what_the_sample_is_built_with(client, bookshop):
    found, unknown = read(client, bookshop["id"])
    assert {"python", "typescript", "fastapi", "react", "sqlite", "sqlalchemy", "stripe", "uvicorn", "docker", "vite"} <= set(found) and unknown == []
    assert "pytest" not in found  # its tests use plain asserts, and nothing names pytest
    assert "7 web addresses" in found["fastapi"]["role"] and "backend/app/routes" in found["fastapi"]["role"]
    assert "charge_card" in found["stripe"]["role"] and "database.py" in found["sqlite"]["role"] and "uvicorn app.main:app" in found["docker"]["role"]
    talk = {w["id"]: w["how"] for w in found["fastapi"]["works_with"]}
    assert "api.ts" in talk["react"] and "main.py" in talk["uvicorn"]
    assert found["python"]["main"] and found["fastapi"]["main"] and not found["css"]["main"]


def test_every_place_exists_and_every_partner_is_listed(client, bookshop):
    lines = lines_of(client, bookshop["id"])
    found, _ = read(client, bookshop["id"])
    for x in found.values():
        assert set(x) == KEYS and x["kind"] in KINDS and x["certainty"] in ("verified", "inferred") and x["role"] and x["where"], x["id"]
        for w in x["where"]:
            source = client.get(f"/api/repositories/{bookshop['id']}/file", params={"path": w["path"]}).json()["content"].splitlines()
            assert 1 <= w["line"] <= lines[w["path"]] and w["text"].replace(" …", "") in " ".join(source[w["line"] - 1].split())
        assert all(w["id"] in found and w["id"] != x["id"] and w["how"] for w in x["works_with"])


def test_levels_answer_different_questions(client, bookshop):
    said = {level: read(client, bookshop["id"], level)[0]["fastapi"] for level in LEVELS}
    assert len({json.dumps([x["what"], x["analogy"], x["why"], x["without"], x["concepts"]]) for x in said.values()}) == 5
    assert said["beginner"]["analogy"] and not said["advanced"]["analogy"] and len({x["role"] for x in said.values()}) == 1
    assert client.get(f"/api/repositories/{bookshop['id']}/technologies", params={"level": "wizard"}).status_code == 422


# ---- nothing is made up ---------------------------------------------------------------------
def test_a_repository_without_frameworks_gets_none(client):
    found, unknown = read(client, import_zip(client, {"lib/a.py": "import os\n\n\ndef one():\n    return os.sep\n"}, "plain")["id"])
    assert set(found) == {"python"} and unknown == []


def test_unknown_libraries_are_named_and_not_explained(client):
    files = {"requirements.txt": "redis\nturbo-widget==1\n", "app.py": "import redis\nimport turbo_widget\n\n\ndef go():\n    return redis.Redis(), turbo_widget.spin()\n"}
    found, unknown = read(client, import_zip(client, files, "odd")["id"])
    assert "redis" in found and "go uses it" in found["redis"]["role"]
    told = [u for u in unknown if u.startswith("turbo")]
    assert told and all("no entry" in u and re.search(r"line \d+", u) for u in told) and not any("turbo" in x["name"].lower() for x in found.values())


def test_examples_and_tests_are_not_the_program(client):
    files = {"shop/core.py": "def total(xs):\n    return sum(xs)\n", "examples/worker.py": "from celery import Celery\n\napp = Celery('x', broker='redis://localhost')\n", "examples/requirements.txt": "celery\n", "docs/conf.py": "import numpy\n",
             "tests/test_core.py": "import pytest\nfrom shop.core import total\n\n\ndef test_total():\n    assert total([1]) == 1\n"}
    found, unknown = read(client, import_zip(client, files, "aside")["id"])
    assert set(found) == {"python", "pytest"} and "celery" not in " ".join(unknown)
    assert "test file" in found["pytest"]["role"] and not found["pytest"]["main"]


def test_hostile_names_stay_plain_text(client):
    evil = "x<script>alert(1)</script>\u202e\u0007"
    files = {"package.json": json.dumps({"name": "e", "dependencies": {evil: "1", "react": "1"}, "scripts": {"\u202ebuild": "vite", "bad": ["x"]}}), "a.js": "import React from 'react';\nexport const a = 1;\n", "Dockerfile": "FROM $(rm -rf /)\nCMD [\"node\", \"\u202ea.js\"]\n",
             "compose.yaml": "services:\n  db:\n    image: postgres:16\n  other:\n    image: \"../../etc/\u202epasswd\"\n", "pom.xml": "<dependency>" * 2000}
    rid = import_zip(client, files, "hostile")["id"]
    found, unknown = read(client, rid)
    assert "react" in found and found["postgresql"]["where"][0]["path"] == "compose.yaml"
    everything = json.dumps([list(found.values()), unknown], ensure_ascii=False)
    assert not re.search("[\u202a-\u202e\u2066-\u2069\u0000-\u0008]", everything)


def test_a_file_alone_can_prove_a_technology(client):
    """Nothing imports or names these tools; only the kind of a file says that they are used."""
    files = {"app.py": "def one():\n    return 1\n", "api/schema.graphql": "type Query {\n  one: Int\n}\n", "db/schema.prisma": "model User {\n  id Int @id\n}\n", "web/Card.astro": "---\nconst a = 1;\n---\n<p>{a}</p>\n",
             "infra/main.tf": "variable \"a\" {}\n", "api/rpc.proto": "syntax = \"proto3\";\nmessage A {}\n", "tests/fixtures/old.graphql": "type Query {\n  two: Int\n}\n"}
    rid = import_zip(client, files, "files only")["id"]
    for level in LEVELS:
        found, _ = read(client, rid, level)
        for name, path in (("graphql", "api/schema.graphql"), ("prisma", "db/schema.prisma"), ("astro", "web/Card.astro"), ("terraform", "infra/main.tf")):
            assert found[name]["role"] and path in {w["path"] for w in found[name]["where"]}, name
    assert client.get(f"/api/repositories/{rid}/technologies/places").status_code == 200


def test_a_technology_that_only_tests_have_as_a_file(client):
    rid = import_zip(client, {"app.py": "def one():\n    return 1\n", "tests/schema.graphql": "type Query {\n  two: Int\n}\n"}, "tests only")["id"]
    found, _ = read(client, rid)
    assert "graphql" not in found or found["graphql"]["role"] and found["graphql"]["where"]

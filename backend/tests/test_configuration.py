"""Settings to the code that reads them, services to what they are built from, and tests to what they check."""

from __future__ import annotations

import pytest
from test_linking import Graph

from codescope.intel.configuring import yaml_items


def configures(files: dict[str, str]) -> set[tuple[str, str, str]]:
    g = Graph(files)
    return {(f"{e.src_file}:{e.line}", f"{e.dst_file}:{g.name(e.dst_symbol)}", e.label) for e in g.linked.edges if e.kind == "configures"}


READS = {
    "python": ("a.py", "import os\n\ndef go():\n    a = os.environ['DB_URL']\n    return os.getenv('DB_URL', '')\n"),
    "javascript": ("a.js", "// process.env.OTHER\nfunction go() { return process.env.DB_URL; }\n"),
    "javascript, several at once": ("a.js", "function go() {\n  const { DB_URL } = process.env;\n}\n"),
    "vite": ("a.ts", "export function go() { return import.meta.env.DB_URL; }\n"),
    "java": ("A.java", "class A { String go() { return System.getenv(\"DB_URL\"); } }\n"),
    "go": ("a.go", "package a\n\nimport \"os\"\n\nfunc read() string { return os.Getenv(\"DB_URL\") }\n"),
    "rust": ("a.rs", "fn go() { let x = std::env::var(\"DB_URL\"); }\n"),
    "ruby": ("a.rb", "def go\n  ENV.fetch('DB_URL')\nend\n"),
    "php": ("a.php", "<?php\nfunction go() { return env('DB_URL', ''); }\n"),
    "csharp": ("A.cs", "class A { string go() { return Environment.GetEnvironmentVariable(\"DB_URL\"); } }\n"),
}


@pytest.mark.parametrize("way", READS)
def test_an_environment_variable_leads_to_the_code_that_reads_it(way):
    path, src = READS[way]
    owner = "A.go" if path in ("A.java", "A.cs") else "read" if way == "go" else "go"
    assert configures({path: src, ".env.example": "# database\nDB_URL=x\nUNUSED=1\n"}) == {(".env.example:2", f"{path}:{owner}", "DB_URL")}


def test_a_variable_that_nobody_describes_is_shown_where_it_is_read():
    rows = [e for e in Graph({"a.py": "import os\nKEY = os.getenv('API_KEY')\n"}).linked.edges if e.kind == "configures"]
    assert [(e.src_file, e.src_symbol, e.line, e.label) for e in rows] == [("a.py", None, 2, "API_KEY")] and "not described" in rows[0].provenance


def test_setting_a_variable_or_reading_a_request_is_not_reading_the_environment():
    files = {"a.py": "import os\n\ndef go(environ):\n    os.environ['MODE'] = 'x'\n    return environ['SCRIPT_NAME']\n", "b.py": "from os import environ\n\ndef go():\n    return environ['MODE'] == 'x'\n"}
    assert configures(files) == {("b.py:4", "b.py:go", "MODE")}


def test_settings_classes_and_modules():
    got = configures({"conf.py": "from pydantic_settings import BaseSettings\n\nclass Settings(BaseSettings):\n    db_url: str\n\n    def f(self): pass\n", ".env.example": "DB_URL=1\n"})
    assert got == {(".env.example:1", "conf.py:Settings", "DB_URL")}
    got = configures({"site/settings.py": "DEBUG = True\nPAGE_SIZE = 20\n", "shop/views.py": "from django.conf import settings\n\ndef listing(r):\n    return settings.PAGE_SIZE\n", "x.py": "def f(settings): return settings.PAGE_SIZE\n"})
    assert got == {("site/settings.py:2", "shop/views.py:listing", "PAGE_SIZE")}


@pytest.mark.parametrize("name,text", [("application.yml", "spring:\n  name: x\napp:\n  mail:\n    from-address: a@b.c\n"), ("application.properties", "spring.name=x\n\n\n\napp.mail.from-address=a@b.c\n")])
def test_spring_properties(name, text):
    java = "class Mail {\n  @Value(\"${app.mail.from-address}\")\n  String from;\n}\n@ConfigurationProperties(prefix = \"app.mail\")\nclass MailSettings {\n  String fromAddress;\n}\n"
    home = f"src/main/resources/{name}"
    assert configures({"Mail.java": java, home: text}) == {(f"{home}:5", "Mail.java:Mail", "app.mail.from-address"), (f"{home}:5", "Mail.java:MailSettings", "app.mail")}


COMPOSE = """services:
  web:
    build: ./web
    ports: ["8080:80"]
    depends_on:
      - api
  api:
    build:
      context: .
      dockerfile: docker/api.Dockerfile
    image: acme/api:1
    environment:
      - DB_URL=postgres://db
    depends_on:
      db:
        condition: service_healthy
  db:
    image: postgres:16
"""


def test_containers_and_pipelines():
    got = configures({
        "compose.yaml": COMPOSE, "web/Dockerfile": "FROM node\nCOPY . .\nCMD [\"node\", \"server.js\"]\n", "web/server.js": "const x = 1;\n", "docker/api.Dockerfile": "FROM python\nCMD uvicorn shop.main:app \\\n  --port 80\n",
        "shop/main.py": "import os\n\ndef db():\n    return os.environ['DB_URL']\n", "k8s/api.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: api\nspec:\n  template:\n    spec:\n      containers:\n        - name: api\n          image: acme/api:2\n",
        ".github/workflows/ci.yml": "on: push\njobs:\n  test:\n    steps:\n      - uses: actions/checkout@v4\n      - run: |\n          pip install x\n          python tools/check.py --all\n", "tools/check.py": "print(1)\n", "values.yaml": "services:\n  a: 1\n"})
    assert got == {("compose.yaml:2", "web/Dockerfile:", "builds"), ("compose.yaml:2", "compose.yaml:services.api", "needs"), ("compose.yaml:7", "docker/api.Dockerfile:", "builds"), ("compose.yaml:7", "compose.yaml:services.db", "needs"),
                   ("compose.yaml:13", "shop/main.py:db", "DB_URL"), ("web/Dockerfile:3", "web/server.js:", "node server.js"), ("docker/api.Dockerfile:2", "shop/main.py:", "uvicorn shop.main:app --port 80"),
                   ("k8s/api.yaml:10", "docker/api.Dockerfile:", "acme/api:2"), (".github/workflows/ci.yml:6", "tools/check.py:", "python tools/check.py --all")}


def test_yaml_lines_and_nesting():
    items = yaml_items("a:\n  - b: 1   # note\n    c: 'x: y'\n  - d\ne: |\n  text: no\n  more\nf: [1, 2]\n")
    assert items == [(("a",), "", 1), (("a", "-", "b"), "1", 2), (("a", "-", "c"), "x: y", 3), (("a", "-"), "d", 4), (("e",), "text: no\nmore\n", 5), (("f",), "[1, 2]", 8)]


# ---- tests --------------------------------------------------------------------------------------
def test_tests_lead_to_what_they_check():
    g = Graph({"shop.py": "from flask import Flask\napp = Flask(__name__)\n\ndef price(): return tax()\n\ndef tax(): return 1\n\n@app.get('/x')\ndef page(): pass\n",
               "tests/test_shop.py": "from shop import price, tax, app\n\ndef make():\n    return tax()\n\ndef test_price():\n    make()\n    assert price() == 1\n\ndef test_page(client):\n    client.get('/x')\n"})
    rows = {(g.name(e.src_symbol), g.name(e.dst_symbol), e.label) for e in g.linked.edges if e.kind == "tests"}
    assert rows == {("test_price", "price", "direct"), ("test_price", "tax", "indirect"), ("test_page", "page", "request")}


def test_rust_tests_stand_in_the_file_they_check():
    g = Graph({"src/lib.rs": "pub fn add(a: i32) -> i32 { a }\n\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn adds() { assert_eq!(add(1), 1); }\n}\n"})
    assert g.to("tests.adds", "tests") == {"src/lib.rs:add": 0.95} or set(g.to("tests.adds", "tests")) == {"src/lib.rs:add"}


def test_javascript_tests_are_known_by_their_title_and_loose_checks_by_their_file():
    g = Graph({"math.js": "export function add(a, b) { return a + b; }\n", "math.test.js": "import { add } from './math';\nit('adds', () => {\n  expect(add(1, 2)).toBe(3);\n});\nassert(add(1, 1) === 2);\n"})
    assert [(e.src_file, g.name(e.src_symbol), g.name(e.dst_symbol), e.line, e.label) for e in g.linked.edges if e.kind == "tests"] == [("math.test.js", "adds", "add", 3, "direct"), ("math.test.js", "", "add", 5, "direct")]

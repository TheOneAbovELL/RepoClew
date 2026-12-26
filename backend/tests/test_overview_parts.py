"""Packages and services of one repository, what connects them, and what stands out."""

from __future__ import annotations

from test_linking import Graph

from repoclew.intel.linking import link
from repoclew.intel.overview import build_overview, file_summary

SHOP = {
    "compose.yaml": "services:\n  web:\n    build: ./web\n    ports: ['80:80']\n    depends_on: [orders]\n  orders:\n    build: ./orders\n    depends_on: [queue]\n  queue:\n    image: rabbitmq:3\n",
    "web/package.json": '{\n  "name": "web",\n  "dependencies": {\n    "shared": "1.0.0"\n  }\n}\n', "web/src/app.js": "import { price } from 'shared';\nfunction load() { fetch('/orders'); }\n", "web/Dockerfile": "FROM node\n",
    "packages/shared/package.json": '{ "name": "shared" }\n', "packages/shared/index.js": "export function price() {}\n",
    "orders/pyproject.toml": "[project]\nname = 'orders'\n", "orders/main.py": "import pika\nfrom fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/orders')\ndef listing(): pass\n", "orders/Dockerfile": "FROM python\n",
}


def overview(files: dict[str, str]) -> dict:
    texts = {p: s for p, s in files.items() if p.endswith((".json", ".toml", "go.mod"))}
    parsed = Graph(files).files
    return build_overview("shop", parsed, {p: s.count("\n") for p, s in files.items()}, link(parsed, texts), texts)


def test_packages_and_services_with_their_evidence():
    units = {u["path"]: u for u in overview(SHOP)["units"]}
    assert {p: (u["name"], u["kind"]) for p, u in units.items()} == {"web": ("web", "service"), "orders": ("orders", "service"), "packages/shared": ("shared", "package")}
    ties = {(d["name"], tuple(d["how"]), d["path"], d["line"]) for d in units["web"]["depends_on"]}
    assert ties == {("shared", ("declared", "imports"), "web/package.json", 4), ("orders", ("requests", "starts after"), "web/src/app.js", 2)}
    assert units["orders"]["depends_on"] == [] and units["web"]["files"] == 3 and units["web"]["ports"] == ["80:80"]


def test_findings_about_running_parts_name_their_evidence():
    seen = {o["title"]: o for o in overview(SHOP)["observations"]}
    assert "2 services" in seen["Several services"]["text"] and "1 connection between" in seen["Several services"]["text"]
    assert {"path": "orders/main.py", "line": 1} in seen["Work handed over by messages"]["evidence"]
    assert all(e["path"] in SHOP and e["line"] >= 1 for o in seen.values() for e in o["evidence"])


def test_one_program_has_no_parts():
    ov = overview({"package.json": '{"name": "x", "dependencies": {"left-pad": "1"}}', "index.js": "const a = 1;\n"})
    assert ov["units"] == [] and not [o for o in ov["observations"] if o["title"] in ("Several services", "Work handed over by messages")]


def test_a_file_tied_to_many_is_named_with_numbers():
    files = {"hub.py": "".join(f"from low{i} import f{i}\n" for i in range(9)) + "\ndef hub(): pass\n"} | {f"low{i}.py": f"def f{i}(): pass\n" for i in range(9)} | {f"up{i}.py": "from hub import hub\n\ndef go():\n    hub()\n" for i in range(10)}
    found = [o for o in overview(files)["observations"] if o["kind"] == "coupling"]
    assert len(found) == 1 and "used by 10 files and uses 9" in found[0]["text"]


def test_roles_of_files():
    roles = overview(SHOP | {"README.md": "# x\n", "tests/test_x.py": "def test_x(): pass\n"})["roles"]
    assert roles == {"program": 3, "infrastructure": 3, "configuration": 3, "documentation": 1, "test": 1}


def test_pages_are_part_of_the_interface_and_not_an_api():
    from test_framework_support import CASES, packed

    from evaluation.frameworks import Project

    p = Project(packed(CASES["angular: routes, selectors and requests"][0]))
    made = build_overview("shop", p.parsed, {x: s.count("\n") for x, s in p.sources.items()}, p.out, p.sources)
    assert made["counts"]["endpoints"] == 0 and made["counts"]["pages"] == 2
    assert "a browser interface with 2 pages" in made["structure"] and "API" not in made["structure"]
    assert "API" not in {m["layer"] for m in made["modules"]}
    assert file_summary("src/app.routes.ts", p.parsed["src/app.routes.ts"], [e for e in p.out.endpoints if e.file == "src/app.routes.ts"]).startswith("Shows the page")

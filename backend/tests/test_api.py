"""The main journey over HTTP: account, project, import, reading, explaining, asking, learning, documents, updating, deleting."""

from __future__ import annotations

import json

import pytest
from conftest import SAMPLE, drain, folder, import_zip, zip_bytes


def ask(client, repo, question, **extra):
    url = f"/api/repositories/{repo['id']}/ask" + (f"?conversation_id={extra.pop('cid')}" if "cid" in extra else "")
    r = client.post(url, json={"question": question, **extra})
    assert r.status_code == 200, r.text
    events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
    assert events[-1]["type"] == "done", events[-1]
    return events[-1] | {"cid": events[0]["conversation_id"]}


def sym(client, repo, name):
    return client.get(f"/api/repositories/{repo['id']}/search", params={"q": name, "mode": "symbols"}).json()["symbols"][0]


def test_sign_in_cycle(new_client):
    c = new_client("cycle@example.com")
    assert c.get("/api/me").json()["email"] == "cycle@example.com"
    c.patch("/api/me", json={"preferences": {"level": "advanced"}})
    assert c.post("/api/auth/logout").status_code == 204 and c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "cycle@example.com", "password": "wrong password"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": " CYCLE@example.com ", "password": "correct horse battery"}).json()["preferences"] == {"level": "advanced"}
    assert c.post("/api/auth/register", json={"email": "cycle@example.com", "password": "correct horse battery"}).status_code == 409
    r = c.post("/api/auth/register", json={"email": "bad", "password": "short"})
    assert r.status_code == 422 and {e["field"] for e in r.json()["errors"]} == {"email", "password"}


def test_import_and_overview(bookshop):
    ov, v = bookshop["overview"], bookshop["version"]
    assert v["number"] == 1 and len(v["content_hash"]) == 64 and v["stats"]["files"] == len(folder(SAMPLE))
    assert ov["about"].startswith("A small online bookshop") and ov["about_source"] == "README.md"
    assert {e["file"] for e in ov["entry_points"]} == {"backend/app/main.py", "web/src/main.tsx"}
    assert ov["counts"]["endpoints"] == 7 and {x["name"] for x in ov["external"]} == {"Stripe"}
    assert {"FastAPI", "React", "SQLAlchemy"} <= set(ov["frameworks"])
    layers = {m["path"]: m["layer"] for m in ov["modules"]}
    assert layers["backend/app/routes"] == "API" and layers["backend/app/services"] == "Logic" and layers["web/src/components"] == "Interface"


def test_source_is_preserved_exactly(client, bookshop):
    tree = client.get(f"/api/repositories/{bookshop['id']}/tree").json()["files"]
    want = folder(SAMPLE)
    assert {f["path"] for f in tree} == set(want)
    for path, data in want.items():
        f = client.get(f"/api/repositories/{bookshop['id']}/file", params={"path": path}).json()
        assert f["content"].encode() == data and f["exact"]


def test_explain_with_repository_context(client, bookshop):
    url = f"/api/repositories/{bookshop['id']}/explain"
    body = {"path": "backend/app/services/checkout.py", "start": 24, "end": 34, "level": "beginner"}
    ex = client.post(url, json=body).json()
    assert ex["title"] == "Function place_order" and ex["ai"] is False and ex["version"] == 1
    assert "`create_order`" in ex["repository_role"] and "`charge_card`" in ex["repository_role"]
    assert {"reserve_stock", "order_total", "charge_card", "create_order"} <= {r["name"] for r in ex["related"]}
    deep = client.post(url, json=body | {"level": "deep"}).json()
    assert deep["simple"] != ex["simple"] and "Module `backend/app/services`" in deep["repository_role"]
    whole = client.post(url, json=body | {"whole_file": True}).json()
    assert whole["whole_file"] and "3 " not in whole["title"] and "The checkout" in whole["simple"]
    assert client.post(url, json=body | {"path": "nope.py"}).status_code == 404
    assert client.post(url, json=body | {"level": "wizard"}).status_code == 422


def test_endpoint_explanation(client, bookshop):
    f = client.get(f"/api/repositories/{bookshop['id']}/file", params={"path": "backend/app/routes/orders.py"}).json()
    s = next(s for s in f["symbols"] if s["name"] == "create_order")
    ex = client.post(f"/api/repositories/{bookshop['id']}/explain", json={"path": f["path"], "start": s["start"], "end": s["end"]}).json()
    assert "when a POST request arrives at `/api/orders`" in ex["repository_role"] and "`submitOrder` sends that request" in ex["repository_role"]
    assert "sends a POST request" in ex["lines"][0]["text"]


def test_navigation(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}"
    d = client.get(f"{base}/definition", params={"path": "backend/app/routes/orders.py", "line": 38, "name": "place_order"}).json()
    assert d["definition"]["path"] == "backend/app/services/checkout.py" and d["certainty"] == "verified"
    d = client.get(f"{base}/definition", params={"path": "backend/app/routes/orders.py", "line": 39, "name": "place_order"}).json()
    assert d["definition"]["path"] == "backend/app/services/checkout.py" and d["certainty"] == "inferred"  # the name is not on that line
    hits = client.get(f"{base}/search", params={"q": "stripe.Charge", "mode": "text"}).json()["text"]
    assert hits["files"][0]["path"].endswith("payments.py") and hits["file_count"] == 1
    assert client.get(f"{base}/search", params={"q": "100%_\\", "mode": "symbols"}).json()["symbols"] == []


def test_execution_flow_crosses_the_network(client, bookshop):
    flow = client.get(f"/api/repositories/{bookshop['id']}/flow/{sym(client, bookshop, 'handleCheckout')['id']}").json()
    assert [u["symbol"]["name"] for u in flow["upstream"]][-1] == "Cart"
    names, node = [], flow["root"]
    while node:
        names.append((node["symbol"]["name"], node["stage"], node["certainty"]))
        node = next((c for c in node["children"] if c["provenance"] != "passed as a value"), None)
    assert names[:4] == [("handleCheckout", "Interface", "verified"), ("submitOrder", "API request", "verified"), ("create_order", "API endpoint", "inferred"), ("place_order", "Code", "verified")]
    text = json.dumps(flow)
    assert '"Database"' in text and "Service (Stripe)" in text


def test_impact(client, bookshop):
    im = client.get(f"/api/repositories/{bookshop['id']}/impact/{sym(client, bookshop, 'subtotal')['id']}").json()
    assert {x["name"] for x in im["direct"]} == {"order_total", "test_subtotal_adds_prices"}
    assert "handleCheckout" in {x["name"] for x in im["indirect"]}
    assert [f"{e['method']} {e['path']}" for e in im["endpoints"]] == ["POST /api/orders"] and im["tests"] == ["backend/tests/test_pricing.py"]


@pytest.mark.parametrize("view,node,edge", [("system", "layer:API", ("layer:Interface", "layer:API")), ("modules", "backend/app/services", ("backend/app/routes", "backend/app/services")), ("api", "ep:POST /api/orders", None), ("calls", None, None)])
def test_architecture_views(client, bookshop, view, node, edge):
    a = client.get(f"/api/repositories/{bookshop['id']}/architecture", params={"view": view}).json()
    ids = {n["id"] for n in a["nodes"]}
    assert ids and all(e["source"] in ids and e["target"] in ids for e in a["edges"])
    assert node is None or node in ids
    assert edge is None or edge in {(e["source"], e["target"]) for e in a["edges"]}


def test_data_view(client, bookshop):
    a = client.get(f"/api/repositories/{bookshop['id']}/architecture", params={"view": "data"}).json()
    label = {n["id"]: n["label"] for n in a["nodes"]}
    assert set(label.values()) == {"Book", "Customer", "Order", "OrderItem"}
    assert {(label[e["source"]], label[e["target"]]) for e in a["edges"]} == {("Order", "Customer"), ("OrderItem", "Order"), ("OrderItem", "Book")}


# question -> text that must appear, files that must be cited
QUESTIONS = [
    ("What does this repository do?", "small online bookshop", {"README.md"}),
    ("Where does application execution begin?", "backend/app/main.py", {"backend/app/main.py", "web/src/main.tsx"}),
    ("How does authentication work?", "verify_password", {"backend/app/security.py", "backend/app/routes/accounts.py"}),
    ("What happens when the user clicks the checkout button?", "charge_card", {"web/src/components/Cart.tsx", "backend/app/services/checkout.py"}),
    ("How does the frontend communicate with the backend?", "POST /api/orders", {"web/src/api.ts", "backend/app/routes/orders.py"}),
    ("Which files implement discounts?", "bulk_discount", {"backend/app/services/pricing.py"}),
    ("Where is charge_card called?", "place_order", {"backend/app/services/checkout.py"}),
    ("How does this service connect to the database?", "Customer", {"backend/app/models.py", "backend/app/database.py"}),
    ("What happens when POST /api/orders is invoked?", "reserve_stock", {"backend/app/routes/orders.py"}),
    ("Why does the function hash_password exist?", "safe to store", {"backend/app/security.py"}),
    ("What depends on order_total?", "place_order", {"backend/app/services/checkout.py"}),
    ("Explain this repository as if I am a beginner", "bookshop", {"README.md"}),
    ("What should I understand before modifying pricing.py?", "checkout.py", {"backend/app/services/checkout.py"}),
]


@pytest.mark.parametrize("question,text,files", QUESTIONS)
def test_assistant_answers_from_the_repository(client, bookshop, question, text, files):
    a = ask(client, bookshop, question)
    assert text in a["content"], a["content"]
    assert files <= {c["path"] for c in a["citations"]}, a["content"]
    real = folder(SAMPLE)
    for c in a["citations"]:
        assert c["path"] in real and f"[{c['id']}]" in a["content"]
        assert 1 <= c["start"]


def test_follow_up_and_selection(client, bookshop):
    first = ask(client, bookshop, "What does order_total do?")
    second = ask(client, bookshop, "Where is it called?", cid=first["cid"])
    assert "place_order" in second["content"]
    sel = ask(client, bookshop, "What does this do?", selection={"path": "backend/app/security.py", "start": 21, "end": 22})
    assert "verify_password" in sel["content"] or "hash_password" in sel["content"]
    conv = client.get(f"/api/repositories/{bookshop['id']}/conversations/{first['cid']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"] * 2


def test_nothing_is_invented_for_an_unknown_topic(client, bookshop):
    a = ask(client, bookshop, "How does the kubernetes blockchain scheduler work?")
    assert "Nothing in this repository matches" in a["content"] and a["citations"] == []


def test_lessons_and_quiz(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}/lessons"
    outline = client.get(base).json()
    kinds = {x["kind"] for x in outline}
    assert {"Orientation", "Foundations", "Module", "Connections"} <= kinds
    real, asked = folder(SAMPLE), 0
    for item in outline:
        x = client.get(f"{base}/{item['key']}").json()
        assert x["blocks"]
        for b in x["blocks"]:
            if b["type"] == "code":
                assert b["code"] in real[b["path"]].decode()
        for q in x["questions"]:
            asked += 1
            assert "answer" not in q and len(set(q["options"])) == len(q["options"]) >= 3
            r = client.post(f"{base}/{item['key']}/answer", json={"question": q["id"], "choice": 0}).json()
            assert r["correct"] == (r["answer"] == 0) and r["why"]
    assert asked >= 8
    key = outline[0]["key"]
    client.put(f"{base}/{key}", json={"done": True})
    assert client.get(base).json()[0]["done"] and client.get(f"{base}/{key}").json()["questions"][0]["given"] == 0


def test_documents_name_their_version(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}/documents"
    real = folder(SAMPLE)
    import re

    for d in client.get(base).json():
        doc = client.post(base, json={"kind": d["kind"]}).json()
        assert f"version 1 (contents `{bookshop['version']['content_hash'][:12]}`)" in doc["content"]
        for path in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", doc["content"]):
            assert path in real, path
    assert "POST" in client.get(f"{base}/api").json()["content"]
    assert client.get(f"{base}/api", params={"download": True}).headers["content-disposition"].endswith('"api.md"')


def test_notes(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}/notes"
    n = client.post(base, json={"path": "backend/app/security.py", "start": 7, "end": 7, "text": "Is this enough?"}).json()
    assert n["snippet"] == "ITERATIONS = 200_000"
    assert client.patch(f"{base}/{n['id']}", json={"text": "Yes"}).json()["text"] == "Yes"
    assert client.delete(f"{base}/{n['id']}").status_code == 204 and client.get(base).json() == []


def test_update_reuses_unchanged_files_and_changes_answers(client):
    files = folder(SAMPLE)
    repo = import_zip(client, files, "evolving")
    url = f"/api/repositories/{repo['id']}"
    p = "backend/app/services/pricing.py"
    changed = files | {p: files[p].replace(b"def subtotal(prices):", b"def add_up(prices):").replace(b"subtotal(prices)", b"add_up(prices)")}
    del changed["backend/tests/test_pricing.py"]
    assert client.post(f"{url}/update", files={"file": ("x.zip", zip_bytes(changed))}).status_code == 202
    assert client.post(f"{url}/update", files={"file": ("x.zip", zip_bytes(changed))}).status_code == 409  # one at a time
    drain()
    now = client.get(url).json()
    assert now["version"]["number"] == 2 and now["version"]["stats"]["reused"] == len(changed) - 1
    assert now["version"]["content_hash"] != repo["version"]["content_hash"]
    assert client.get(f"{url}/search", params={"q": "subtotal", "mode": "symbols"}).json()["symbols"] == []
    ex = client.post(f"{url}/explain", json={"path": p, "start": 7, "end": 12}).json()
    assert ex["title"] == "Function add_up" and ex["version"] == 2 and "order_total" in ex["repository_role"]
    assert client.get(f"{url}/file", params={"path": "backend/tests/test_pricing.py"}).status_code == 404
    for _ in range(3):  # old versions and their storage are pruned
        client.post(f"{url}/update", files={"file": ("x.zip", zip_bytes(files))})
        drain()
    assert [v["number"] for v in client.get(f"{url}/versions").json()] == [5, 4, 3]
    assert client.get(f"{url}/file", params={"path": "README.md"}).json()["content"].encode() == files["README.md"]


def test_deleting_removes_everything(client, env):
    repo = import_zip(client, {"a.py": "x = 1\n"}, "gone")
    assert (env / "storage" / repo["id"]).exists()
    assert client.delete(f"/api/repositories/{repo['id']}").status_code == 204
    assert not (env / "storage" / repo["id"]).exists() and client.get(f"/api/repositories/{repo['id']}").status_code == 404


def test_account_deletion(new_client, env):
    c = new_client("leaving@example.com")
    repo = import_zip(c, {"a.py": "x = 1\n"}, "mine")
    assert c.post("/api/me/delete", json={"password": "nope"}).status_code == 403
    assert c.post("/api/me/delete", json={"password": "correct horse battery"}).status_code == 204
    assert not (env / "storage" / repo["id"]).exists() and c.get("/api/me").status_code == 401
    from sqlalchemy import func, select

    from codescope.db import session_scope
    from codescope.models import Repository

    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Repository).where(Repository.id == repo["id"])) == 0


def test_health(client):
    assert client.get("/healthz").json()["status"] == "ok" and client.get("/readyz").json()["jobs_waiting"] == 0


def test_lessons_and_layers_put_the_program_first(client):
    repo = import_zip(client, {"src/app.py": "def run():\n    return go()\n\n\ndef go():\n    return 1\n" * 2, ".github/workflows/ci.yml": "on: push\njobs:\n  a:\n    steps: []\n    name: x\n    env: {}\n", "benches/speed.py": "def measure():\n    pass\n" * 4, "docs/conf.py": "def setup(app):\n    pass\n" * 4}, "layers")
    layers = {m["path"]: m["layer"] for m in repo["overview"]["modules"]}
    assert layers["benches"] == "Supporting" and layers["docs"] == "Documentation" and layers["src"] == "Logic"
    lessons = client.get(f"/api/repositories/{repo['id']}/lessons").json()
    assert [x["title"] for x in lessons if x["kind"] == "Module"] == ["src"]


def test_an_address_that_is_not_certain_says_so_everywhere(client):
    """A router whose prefix the source does not settle must never look like a known address."""
    files = {"server.js": "const express = require('express');\nconst pets = require('./pets');\nconst app = express();\napp.use(process.env.BASE + '/v1', pets);\napp.get('/health', (req, res) => res.json(1));\napp.listen(1);\n",
             "pets.js": "const express = require('express');\nconst router = express.Router();\nfunction show(req, res) { res.json(1); }\nrouter.get('/show', show);\nmodule.exports = router;\n"}
    repo = import_zip(client, files, "doubt")
    base = f"/api/repositories/{repo['id']}"
    nodes = {n["path"]: n for n in client.get(f"{base}/architecture", params={"view": "api"}).json()["nodes"] if n["type"] == "endpoint"}
    assert nodes["pets.js"]["certainty"] == "inferred" and "prefix" in nodes["pets.js"]["note"] and nodes["server.js"]["certainty"] == "verified" and not nodes["server.js"]["note"]
    text = client.post(f"{base}/documents", json={"kind": "api"}).json()["content"]
    assert text.count("This address is not certain") == 1
    shown = client.get(f"{base}/context", params={"path": "pets.js", "start": 3, "end": 3}).json()["endpoints"]
    assert [(e["certainty"], bool(e["note"])) for e in shown] == [("inferred", True)]
    starts = [x for x in client.get(f"{base}/flows").json() if x["group"] == "API endpoints" and x["symbol"]["name"] == "show"]
    assert [(x["certainty"], bool(x["note"])) for x in starts] == [("inferred", True)]

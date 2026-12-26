"""Sign-in, events and infrastructure. What has to be found was written down from the source before looking at the answers."""

import pytest
from conftest import import_zip

FILES = {
    "requirements.txt": "fastapi\ncelery\nkafka-python\n",
    "api/main.py": '''from fastapi import Depends, FastAPI, HTTPException, Request

from api.jobs import producer, send_receipt

app = FastAPI()


def current_user(request: Request):
    """Finds the person behind a request."""
    if not request.headers.get("x"):
        raise HTTPException(401)
    return 1


def require_admin(user=Depends(current_user)):
    if user != 1:
        raise HTTPException(403)


@app.post("/login")
def login(body: dict):
    return create_session(body)


def create_session(body):
    return "token"


@app.get("/orders")
def orders(user=Depends(current_user)):
    return []


@app.delete("/orders/{id}")
def drop(id: int, admin=Depends(require_admin)):
    return id


@app.get("/invoices")
def invoices(request: Request):
    check_owner(request)
    return []


def check_owner(request):
    return True


@app.get("/health")
def health():
    return "ok"


@app.post("/pay")
def pay(user=Depends(current_user)):
    send_receipt.delay(1)
    producer.send("order-paid", b"")
''',
    "api/jobs.py": '''from celery import shared_task
from kafka import KafkaConsumer, KafkaProducer

producer = KafkaProducer()


@shared_task
def send_receipt(id):
    """Sends a receipt."""


def forgotten():
    producer.send("nobody-listens", b"")


def ship():
    for m in KafkaConsumer("order-paid"):
        print(m)
''',
    "api/Dockerfile": "FROM python:3.12\nCOPY . .\nCMD [\"python\", \"main.py\"]\n",
    "docker-compose.yml": "services:\n  api:\n    build: ./api\n    depends_on: [db]\n    ports: ['8000:8000']\n  db:\n    image: postgres:16\n",
    "k8s/api.yaml": "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: api\nspec:\n  template:\n    metadata:\n      labels:\n        app: api\n    spec:\n      containers:\n        - name: api\n          image: acme/api:1\n---\napiVersion: v1\nkind: Service\nmetadata:\n  name: api-inside\nspec:\n  selector:\n    app: api\n---\napiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata:\n  name: front\nspec:\n  rules:\n    - host: shop.example\n      http:\n        paths:\n          - path: /\n            backend:\n              service:\n                name: api-inside\n",
    "infra/main.tf": 'resource "aws_db_instance" "main" {\n  engine = "postgres"\n  vpc_security_group_ids = [aws_security_group.db.id]\n}\nresource "aws_security_group" "db" {\n  name = "db"\n}\n',
    ".github/workflows/ci.yml": "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest\n  deploy:\n    needs: test\n    runs-on: ubuntu-latest\n    steps:\n      - run: kubectl apply -f k8s\n",
}


@pytest.fixture(scope="module")
def base(client):
    return f"/api/repositories/{import_zip(client, FILES, 'aspects')['id']}"


def test_which_routes_ask_who_is_there(client, base):
    d = client.get(f"{base}/access").json()
    said = {f"{r['method']} {r['path']}": (r["state"], {(c["name"], c["kind"]) for c in r["checks"]}) for r in d["routes"]}
    assert said["GET /orders"] == ("checked", {("current_user", "sign-in")})
    assert said["DELETE /orders/{id}"][0] == "checked" and ("require_admin", "permission") in said["DELETE /orders/{id}"][1]
    assert said["GET /invoices"] == ("inside", {("check_owner", "permission")})
    assert said["GET /health"] == ("none found", set())
    assert said["POST /login"][0] in ("inside", "none found")
    assert d["counts"]["none found"] == sum(r["state"] == "none found" for r in d["routes"])
    top = d["checks"][0]
    assert top["name"] == "current_user" and top["text"] == "Finds the person behind a request."
    assert {(w["what"], p["name"]) for w in d["ways"] for p in w["places"]} == {("Signs people in or out", "login"), ("Makes or reads tokens and sessions", "create_session"), ("Finds out who is asking", "current_user")}
    assert "does not mean" in d["limits"][0]


def edges(d: dict) -> set[tuple[str, str, str]]:
    name = {n["id"]: n["label"] for n in d["nodes"]}
    return {(name[e["source"]], e["label"] or e["kind"], name[e["target"]]) for e in d["edges"]}


def test_events_with_both_sides(client, base):
    d = client.get(f"{base}/architecture", params={"view": "events"}).json()
    assert {("pay", "sends", "send_receipt"), ("pay", "sends", "order-paid"), ("order-paid", "is picked up by", "ship"), ("forgotten", "sends", "nobody-listens")} <= edges(d), edges(d)
    lonely = next(n for n in d["nodes"] if n["label"] == "nobody-listens")
    assert "Nothing in this repository was found that handles it" in lonely["detail"] and lonely["line"]


def test_containers_workloads_resources_and_jobs(client, base):
    d = client.get(f"{base}/architecture", params={"view": "infrastructure"}).json()
    assert edges(d) == {("api", "is built from", "api image"), ("api", "starts after", "db"), ("api image", "starts", "main.py"), ("api", "runs", "api image"), ("api-inside", "leads to", "api"), ("front", "leads to", "api-inside"),
                        ("aws_db_instance.main", "uses", "aws_security_group.db"), ("deploy", "waits for", "test")}, edges(d)
    kinds = {(n["label"], n["type"]) for n in d["nodes"]}
    assert {("db", "service"), ("api", "service"), ("api", "workload"), ("front", "route"), ("deploy", "job"), ("aws_db_instance.main", "resource")} <= kinds
    assert next(e for e in d["edges"] if e["label"] == "runs")["certainty"] == "inferred", "an image name against a folder is a guess"
    for n in d["nodes"]:
        assert client.get(f"{base}/file", params={"path": n["path"]}).json()["lines"] >= n["line"], n


def test_nothing_to_show_and_strangers(client, new_client):
    small = f"/api/repositories/{import_zip(client, {'a.py': 'def a(): ...'}, 'small')['id']}"
    assert client.get(f"{small}/architecture", params={"view": "events"}).json() == {"nodes": [], "edges": []} == client.get(f"{small}/architecture", params={"view": "infrastructure"}).json()
    assert client.get(f"{small}/access").json()["routes"] == []
    assert new_client("aspects-stranger@example.com").get(f"{small}/access").status_code == 404

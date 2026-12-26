"""The catalogue of flows. Every expected step was read off the sources below by hand."""

from __future__ import annotations

import pytest
from conftest import import_zip

SHOP = {
    "app/db.py": "from sqlalchemy.orm import DeclarativeBase\n\n\nclass Base(DeclarativeBase):\n    pass\n",
    "app/models.py": "from sqlalchemy.orm import Mapped, mapped_column\n\nfrom app.db import Base\n\n\nclass Parcel(Base):\n    __tablename__ = \"parcels\"\n    id: Mapped[int] = mapped_column(primary_key=True)\n    label: Mapped[str]\n",
    "app/work.py": "from app.models import Parcel\n\n\ndef clean(text):\n    return text.strip()\n\n\ndef keep(session, text):\n    parcel = Parcel(label=clean(text))\n    session.add(parcel)\n    return parcel\n\n\ndef guess(thing):\n    return thing.settle_account()\n",
    "app/account.py": "class Account:\n    def settle_account(self):\n        return 1\n",
    "app/tasks.py": "from celery import shared_task\n\nfrom app.work import clean\n\n\n@shared_task\ndef send_label(text):\n    \"\"\"Print the label.\"\"\"\n    return clean(text)\n",
    "app/main.py": "from fastapi import FastAPI\n\nfrom app.tasks import send_label\nfrom app.work import guess, keep\n\napp = FastAPI()\n\n\n@app.post(\"/parcels\")\ndef create_parcel(text: str, session):\n    \"\"\"Accept a parcel, and print its label later.\"\"\"\n    keep(session, text)\n    send_label.delay(text)\n    return {\"id\": 1}\n\n\n@app.get(\"/guess\")\ndef guessing(thing):\n    return guess(thing)\n\n\n@app.get(\"/health\")\ndef health():\n    return \"ok\"\n",
    "app/cli.py": "import click\n\nfrom app.work import keep\n\n\n@click.command(\"load-parcels\")\ndef load(path):\n    keep(None, path)\n",
    "web/api.ts": "export async function send(text: string) {\n  return fetch(\"/parcels\", { method: \"POST\", body: text });\n}\n",
    "web/Form.tsx": "import { send } from \"./api\";\n\nexport function Form() {\n  function handleSend() {\n    send(\"x\");\n  }\n  return <button onClick={handleSend}>Send</button>;\n}\n",
    "tests/test_work.py": "from app.work import clean, keep\n\n\ndef test_keep():\n    assert keep(None, clean(\"a\"))\n",
}
HELPED = "from lib.core import engine\n\n\ndef {0}_all(x):\n    return engine(x)\n"
LIBRARY = {
    "pyproject.toml": "[project]\nname = \"lib\"\nversion = \"1\"\n",
    "lib/__init__.py": "from lib.core import render_page\n",
    "lib/core.py": "def _low(x):\n    return x\n\n\ndef middle(x):\n    return _low(x)\n\n\ndef engine(x):\n    return middle(x)\n\n\ndef parse(text):\n    return text\n\n\ndef render_page(text):\n    \"\"\"Render a page.\"\"\"\n    return middle(parse(text))\n",
} | {f"lib/part_{n}.py": HELPED.format(n) for n in "abcdefgh"}


@pytest.fixture(scope="module")
def shop(client):
    return f"/api/repositories/{import_zip(client, SHOP, 'shop')['id']}"


@pytest.fixture(scope="module")
def flows(client, shop):
    r = client.get(f"{shop}/catalogue")
    assert r.status_code == 200, r.text
    return {f["name"]: f for f in r.json()["flows"]}


def steps(f: dict) -> list[tuple]:
    return [(s["step"], s["from"], s["name"], s["does"]) for s in f["steps"]]


def test_a_request_is_followed_to_the_stored_data_and_to_the_queue(flows):
    f = flows["Accept a parcel: POST /parcels"]
    assert steps(f) == [(1, 0, "create_parcel", "start"), (2, 1, "keep", "call"), (3, 2, "clean", "call"), (4, 2, "Parcel", "data"), (5, 1, "send_label", "event")]
    assert [(d["name"], d["access"]) for d in f["touches"]["data"]] == [("Parcel", "writes")] and len(f["touches"]["events"]) == 1
    assert [(s["at"], s["at_line"]) for s in f["steps"][1:]] == [("app/main.py", 12), ("app/work.py", 9), ("app/work.py", 10), ("app/main.py", 13)]


def test_a_flow_ends_where_work_is_handed_on_and_names_the_flow_that_continues(flows):
    by_id = {f["id"]: f for f in flows.values()}
    handed = flows["Accept a parcel: POST /parcels"]["steps"][-1]
    assert by_id[handed["continues"]]["kind"] == "event" and [s[2] for s in steps(by_id[handed["continues"]])] == ["send_label", "clean"]
    click = next(f for f in flows.values() if f["kind"] == "action")
    assert click["name"] == "Handle send: onClick" and [s[2:] for s in steps(click)] == [("handleSend", "start"), ("send", "call"), ("create_parcel", "request")]
    assert by_id[click["steps"][-1]["continues"]]["name"] == "Accept a parcel: POST /parcels" and click["steps"][-1]["certainty"] == "inferred"


def test_an_equal_name_alone_is_not_followed(flows):
    assert [s[2] for s in steps(flows["Guessing: GET /guess"])] == ["guessing", "guess"]


def test_every_kind_of_start_is_found_and_tests_are_not(flows):
    assert flows["Load: command load-parcels"]["touches"]["data"][0]["name"] == "Parcel"
    assert {f["kind"] for f in flows.values()} == {"endpoint", "action", "event", "command"}
    assert "Health: GET /health" in flows and not any("test" in f["path"] for f in flows.values())


def test_a_symbol_knows_its_flows_and_its_step_there(client, shop):
    s = next(s for s in client.get(f"{shop}/search", params={"q": "clean", "mode": "symbols"}).json()["symbols"] if s["name"] == "clean")
    r = client.get(f"{shop}/catalogue", params={"symbol_id": s["id"]}).json()
    assert {f["name"]: f["at"] for f in r["flows"]} == {"Accept a parcel: POST /parcels": [3], "Print the label: send_label": [2], "Load: command load-parcels": [3]}
    s = next(s for s in client.get(f"{shop}/search", params={"q": "settle_account", "mode": "symbols"}).json()["symbols"])
    r = client.get(f"{shop}/catalogue", params={"symbol_id": s["id"]}).json()
    assert r["flows"] == [] and "does not show that it is unused" in r["limits"][0]


def test_the_order_is_stable_and_pages_fit_together(client, shop):
    from codescope.services import flows as module

    whole = client.get(f"{shop}/catalogue").json()
    module._ready.clear()
    parts = [client.get(f"{shop}/catalogue", params={"limit": 2, "offset": n}).json()["flows"] for n in range(0, whole["total"], 2)]
    assert [f["id"] for p in parts for f in p] == [f["id"] for f in whole["flows"]] and [f["rank"] for f in whole["flows"]] == list(range(1, whole["total"] + 1))
    assert {f["kind"] for f in client.get(f"{shop}/catalogue", params={"kind": "endpoint"}).json()["flows"]} == {"endpoint"}


def test_a_library_shows_what_it_offers_and_one_helper_does_not_fill_the_list(client):
    r = client.get(f"/api/repositories/{import_zip(client, LIBRARY, 'library')['id']}/catalogue").json()
    names = [f["name"] for f in r["flows"]]
    assert names[0] == "Render a page: render_page()" and "judgement" in " ".join(r["limits"])
    same = [n for n in names if n.endswith("_all()")]
    assert len(same) == 3 and r["left_out"]["same work"] == 5  # eight functions only hand their value to engine()
    assert not any(f["symbol"]["name"] in ("engine", "middle") for f in r["flows"]) and r["left_out"]["contained"] == 2


def test_strangers_and_bad_requests(client, new_client, shop):
    assert new_client("flows-stranger@example.com").get(f"{shop}/catalogue").status_code == 404
    assert client.get(f"{shop}/catalogue", params={"symbol_id": 0}).status_code == 422 and client.get(f"{shop}/catalogue", params={"symbol_id": 999_999}).status_code == 404

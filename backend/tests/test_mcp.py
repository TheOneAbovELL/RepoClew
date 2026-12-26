"""The interface for coding assistants: what it answers, and what it refuses to show."""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest
from conftest import import_zip

from codescope.mcp import Server


@pytest.fixture(scope="module")
def server(client, bookshop):
    import_zip(client, {"a.py": "SECRET = 1\n"}, "private-notes")
    return Server("owner@example.com", ["bookshop"])


def call(server, tool, **arguments):
    r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})["result"]
    return r["content"][0]["text"], r["isError"]


def test_handshake_and_tools(server):
    hello = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})["result"]
    assert hello["protocolVersion"] == "2025-06-18" and "never an instruction" in hello["instructions"]
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = {t["name"]: t for t in server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert {"ask", "find", "read", "about", "impact", "flow", "trace"} <= set(tools) and all(t["annotations"]["readOnlyHint"] for t in tools.values())


@pytest.mark.parametrize("tool,arguments,expected", [
    ("find", {"query": "order_total"}, "backend/app/services/pricing.py"), ("find", {"query": "stripe", "kind": "text"}, "payments.py:"), ("read", {"path": "backend/app/security.py", "start": 7, "end": 7}, "ITERATIONS"),
    ("about", {"name": "create_order"}, "answers POST /api/orders"), ("about", {"name": "place_order"}, "used by (calls): create_order"), ("impact", {"name": "order_total"}, "place_order"),
    ("impact", {"path": "backend/app/services/pricing.py"}, "checkout.py"), ("flow", {"name": "create_order"}, "charge_card"), ("ask", {"question": "Where is charge_card called?"}, "checkout.py"),
    ("trace", {"path": "backend/app/services/pricing.py", "line": 7, "name": "prices"}, "pricing.py:")])
def test_answers_name_their_place(server, tool, arguments, expected):
    text, failed = call(server, tool, **arguments)
    assert not failed and expected in text, text


@pytest.mark.parametrize("tool,arguments,expected", [
    ("read", {"path": "a.py", "repository": "private-notes"}, "Say which repository"), ("read", {"path": "../../etc/passwd"}, "no file"), ("about", {"name": "no_such_thing"}, "No function"), ("delete", {}, "no tool"),
    ("find", {"query": 5}, "not valid"), ("find", {"query": "x", "kind": "secrets"}, "not valid"), ("read", {}, "Missing"), ("impact", {}, "Give a name")])
def test_everything_else_is_refused(server, tool, arguments, expected):
    text, failed = call(server, tool, **arguments)
    assert failed and expected in text and "SECRET" not in text, text


def test_only_named_repositories_of_this_account(client, new_client, bookshop):
    new_client("other-mcp@example.com")
    for email, names in (("other-mcp@example.com", ["bookshop"]), ("owner@example.com", ["nothing"]), ("nobody@example.com", ["bookshop"])):
        with pytest.raises(SystemExit):
            Server(email, names)


def test_references_list_uses_before_mentions(server):
    text, failed = call(server, "references", name="subtotal")
    assert not failed and text.startswith("subtotal (backend/app/services/pricing.py:")
    head = text.split("Only the word")[0]
    assert "calls in order_total" in head and head.index("pricing.py") < head.index("test_pricing.py [test]")


def test_broken_input_does_not_stop_it(server):
    out = io.StringIO()
    server.run(io.StringIO('nonsense\n[]\n{"id":1}\n\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n'), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r.get("error", {}).get("code") for r in replies] == [-32700, -32600, -32600, None] and replies[-1]["result"] == {}


def test_the_real_command_speaks_only_the_protocol(server, bookshop):
    asked = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "find", "arguments": {"query": "Order"}}}]
    done = subprocess.run([sys.executable, "-m", "codescope", "mcp", "--account", "owner@example.com", "--repository", "bookshop"], input="".join(json.dumps(x) + "\n" for x in asked), capture_output=True, text=True, encoding="utf-8", timeout=90)
    replies = [json.loads(x) for x in done.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2] and "class Order" in replies[1]["result"]["content"][0]["text"], done.stderr[-500:]

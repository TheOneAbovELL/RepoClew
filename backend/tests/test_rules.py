"""Rules for allowed dependencies. The sample breaks some on purpose; what breaks was read in its source first."""

import pytest
from conftest import drain, import_zip, zip_bytes

FILES = {
    "shop/web/page.py": "from shop.core.price import total\nfrom shop.store.db import find\n\n\ndef show(x):\n    return total(find(x))\n",
    "shop/core/price.py": "from shop.core import tax\n\n\ndef total(x):\n    return tax.add(x)\n",
    "shop/core/tax.py": "import shop.core.price\n\n\ndef add(x):\n    return shop.core.price.total(x)\n",
    "shop/store/db.py": "def find(x):\n    return x\n",
    "tests/test_page.py": "from shop.store.db import find\nfrom shop.web.page import show\n\n\ndef test_show():\n    assert show(find(1))\n",
    "shop/__init__.py": "", "shop/web/__init__.py": "", "shop/core/__init__.py": "", "shop/store/__init__.py": "",
}
WEB = {"kind": "never", "from": "shop/web", "to": ["shop/store"], "why": "Pages ask the core."}


@pytest.fixture(scope="module")
def base(client):
    return f"/api/repositories/{import_zip(client, FILES, 'rules')['id']}"


def attempt(client, base, *rules):
    r = client.post(f"{base}/rules/try", json={"rules": list(rules)})
    assert r.status_code == 200, r.text
    return r.json()["rules"]


def test_a_forbidden_dependency_is_found_with_its_lines(client, base):
    (r,) = attempt(client, base, WEB)
    assert r["state"] == "broken" and r["why"] == "Pages ask the core."
    assert {(p["path"], p["line"], p["to"]) for p in r["places"]} == {("shop/web/page.py", 2, "shop/store/db.py"), ("shop/web/page.py", 6, "shop/store/db.py")}
    assert next(p for p in r["places"] if p["line"] == 2)["text"] == "from shop.store.db import find"


@pytest.mark.parametrize(("rule", "state"), [
    ({"kind": "never", "from": "shop/store", "to": ["shop/web", "shop/core"]}, "kept"),
    ({"kind": "only", "from": "shop/web", "to": ["shop/core", "shop/store"]}, "kept"),
    ({"kind": "only", "from": "shop/web", "to": ["shop/core"]}, "broken"),
    ({"kind": "only", "from": "shop/store"}, "kept"),
    ({"kind": "no-circles", "from": "shop"}, "broken"),
    ({"kind": "no-circles", "from": "shop/web"}, "kept"),
    ({"kind": "never", "from": "shop/*/page.py", "to": ["**/db.py"]}, "broken"),
    ({"kind": "never", "from": "shop/webs", "to": ["shop/store"]}, "no files"),
    ({"kind": "never", "from": "tests", "to": ["shop/store"]}, "no files"),
    ({"kind": "never", "from": "tests", "to": ["shop/store"], "tests": True}, "broken"),
])
def test_kinds_of_rules(client, base, rule, state):
    assert attempt(client, base, rule)[0]["state"] == state


def test_rules_are_kept_and_checked_again_in_the_next_version(client, base):
    assert client.get(f"{base}/rules").json()["rules"] == []
    kept = client.put(f"{base}/rules", json={"rules": [WEB]}).json()
    assert kept["broken"] == 1 and kept["author"] == "Test"
    client.post(f"{base}/update", files={"file": ("x.zip", zip_bytes(FILES | {"shop/web/page.py": "from shop.core.price import total\n\n\ndef show(x):\n    return total(x)\n"}))})
    drain()
    now = client.get(f"{base}/rules").json()
    assert now["broken"] == 0 and now["rules"][0]["state"] == "kept" and now["rules"][0]["places"] == []


@pytest.mark.parametrize("rule", [{"kind": "never", "from": "shop"}, {"kind": "never", "from": "", "to": ["a"]}, {"kind": "never", "from": "../x", "to": ["a"]}, {"kind": "maybe", "from": "a", "to": ["b"]}, {"kind": "only", "from": "*" * 9, "to": ["b"]}])
def test_what_is_no_rule(client, base, rule):
    assert client.put(f"{base}/rules", json={"rules": [rule]}).status_code == 422

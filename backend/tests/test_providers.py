"""Providers with a key of one's own: storage, order, limits, fallback and consent. A local server stands in for every company."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from conftest import SAMPLE, folder, import_zip

KEY = "gsk_very-secret-key-1234"


class Stand(BaseHTTPRequestHandler):
    """One company: what it answers is set by the test."""

    def log_message(self, *a) -> None:  # noqa: ANN002
        pass

    def _say(self, status: int, body: dict | None = None, headers: dict | None = None) -> None:
        raw = json.dumps(body or {}).encode()
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        s = self.server
        s.seen.append(("GET", self.path, self.headers.get("authorization"), None))
        self._say(401) if s.mode == "key" else self._say(200, {"data": [{"id": "big"}, {"id": "small"}, {"id": "whisper-large"}]})

    def do_POST(self) -> None:
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        s.seen.append(("POST", self.path, self.headers.get("authorization"), body))
        mode = s.modes.pop(0) if s.modes else s.mode
        if mode in ("key", "limit", "soon", "size", "broken"):
            return self._say({"key": 401, "limit": 429, "soon": 429, "size": 413, "broken": 500}[mode], {}, {"retry-after": {"limit": "120", "soon": "1"}.get(mode, "")} if mode in ("limit", "soon") else {})
        if not body.get("stream"):
            text = json.dumps({"summary": "It sells books.", "facts": [{"text": "x", "evidence": "E1"}], "simple": f"By {s.name}.", "lines": []})
            return self._say(200, {"choices": [{"message": {"content": text}, "finish_reason": "length" if mode == "cut" else "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 20}})
        self.send_response(200)
        self.end_headers()
        for d in ({"choices": [{"delta": {"content": f"{s.name} says so [E1]."}}]}, {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}):
            self.wfile.write(f"data: {json.dumps(d)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture
def company():
    made = []

    def make(name: str):
        s = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
        s.name, s.mode, s.modes, s.seen, s.url = name, "ok", [], [], f"http://127.0.0.1:{s.server_address[1]}/v1"
        threading.Thread(target=s.serve_forever, daemon=True).start()
        made.append(s)
        return s

    yield make
    for s in made:
        s.shutdown()


@pytest.fixture(scope="module")
def somebody(new_client):
    c = new_client("own-provider@example.com")
    return c, f"/api/repositories/{import_zip(c, folder(SAMPLE), 'own')['id']}"


@pytest.fixture
def person(somebody):
    """Somebody with a repository for which AI is on, and no provider yet."""
    c, repo = somebody
    c.patch(repo, json={"ai_enabled": True})
    yield c, repo
    for p in c.get("/api/ai/providers").json()["providers"]:
        c.delete(f"/api/ai/providers/{p['id']}")


def add(c, s, **change) -> dict:
    p = c.post("/api/ai/providers", json={"vendor": "custom", "base_url": s.url, "key": KEY}).json()
    return c.patch(f"/api/ai/providers/{p['id']}", json={"model": "big"} | change).json()


def ask(c, repo: str, question: str = "What happens when an order is placed?") -> dict:
    r = c.post(f"{repo}/ask", json={"question": question})
    return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")][-1]


def posts(s) -> list[dict]:
    return [b for m, _, _, b in s.seen if m == "POST"]


def test_a_key_goes_in_and_never_comes_out(person, company, env):
    c, _ = person
    p = add(c, company("One"))
    assert p["key_hint"] == "1234" and p["has_key"]
    everything = c.get("/api/ai/providers").text + json.dumps(p) + c.get("/api/me").text
    assert KEY not in everything and KEY.encode() not in b"".join(f.read_bytes() for f in env.glob("codescope.db*"))


def test_checking_sends_no_code_and_lists_models_for_text(person, company):
    c, _ = person
    s = company("One")
    p = add(c, s)
    r = c.post(f"/api/ai/providers/{p['id']}/check").json()
    assert r["ok"] and r["models"] == ["big", "small"] and not posts(s)
    assert s.seen[0][2] == f"Bearer {KEY}"
    c.patch(f"/api/ai/providers/{p['id']}", json={"model": "gone"})
    assert c.post(f"/api/ai/providers/{p['id']}/check").json()["kind"] == "model"
    s.mode = "key"
    assert c.post(f"/api/ai/providers/{p['id']}/check").json()["kind"] == "key"
    assert c.get("/api/ai/providers").json()["providers"][0]["status"] == "key"


def test_the_answer_is_built_on_the_static_one(person, company):
    c, repo = person
    s = company("One")
    add(c, s)
    a = ask(c, repo)
    assert a["ai"] and a["content"].startswith("One says so [E1]") and a["citations"]
    said = posts(s)[0]["messages"][-1]["content"]
    assert "WHAT STATIC ANALYSIS FOUND" in said and "create_order" in said and "def create_order" in said
    assert c.get("/api/ai/providers").json()["providers"][0]["used_today"] == 120


def test_nothing_is_sent_without_consent_or_when_switched_off(person, company):
    c, repo = person
    s = company("One")
    p = add(c, s)
    c.patch(repo, json={"ai_enabled": False})
    assert ask(c, repo)["ai"] is False
    c.patch(repo, json={"ai_enabled": True})
    c.patch(f"/api/ai/providers/{p['id']}", json={"enabled": False})
    assert ask(c, repo)["ai"] is False and not s.seen
    assert c.get("/api/ai/providers").json()["receivers"] == []


def test_another_company_sees_code_only_where_that_was_allowed(person, company):
    c, repo = person
    one, two = company("One"), company("Two")
    add(c, one)
    second = add(c, two)
    one.mode = "key"
    a = ask(c, repo)
    assert a["ai"] is False and "rejected the configured key" in a["notice"] and not two.seen
    c.patch(f"/api/ai/providers/{second['id']}", json={"fallback": True})
    a = ask(c, repo)
    assert a["ai"] and a["content"].startswith("Two says so") and "127.0.0.1" in a["engine"] and len(posts(two)) == 1
    assert len(c.get("/api/ai/providers").json()["receivers"]) == 2


def test_a_limit_is_respected(person, company):
    """A short wait is waited for, a long one is told, and the provider is left alone until it is over."""
    c, repo = person
    s = company("One")
    p = add(c, s)
    s.modes = ["soon"]
    assert ask(c, repo)["ai"] and len(posts(s)) == 2
    s.mode = "limit"
    a = ask(c, repo)
    assert a["ai"] is False and "limiting requests" in a["notice"] and a["content"]
    sent = len(posts(s))
    a = ask(c, repo)
    assert len(posts(s)) == sent and "can be used again in 2 minutes" in a["notice"]
    assert c.get("/api/ai/providers").json()["providers"][0]["paused_seconds"] > 60
    s.mode = "ok"
    c.patch(f"/api/ai/providers/{p['id']}", json={"model": "small"})
    assert ask(c, repo)["ai"]


def test_the_daily_limit_of_the_owner_holds(person, company):
    c, repo = person
    s = company("One")
    add(c, s, daily_tokens=100)
    assert ask(c, repo)["ai"]
    a = ask(c, repo)
    assert a["ai"] is False and "daily limit that you set" in a["notice"] and len(posts(s)) == 1


@pytest.mark.parametrize("tokens", [2_500, 4_500, 24_000])
def test_every_request_fits_the_provider(person, company, tokens):
    c, repo = person
    s = company("One")
    add(c, s, input_tokens=tokens)
    a = ask(c, repo)
    c.post(f"{repo}/explain", json={"path": "backend/app/routes/orders.py", "start": 1, "end": 60, "level": "deep"})
    c.get(f"{repo}/summary", params={"level": "repository"})
    c.post(f"{repo}/documents", json={"kind": "overview"})
    ask(c, repo, "And how is the price worked out?")
    sizes = [len(json.dumps(b["messages"], ensure_ascii=False)) // 3 for b in posts(s)]
    assert a["ai"] and len(sizes) == 5 and max(sizes) <= tokens * 1.15, sizes


def test_a_half_answer_is_not_passed_off_as_whole(person, company):
    c, repo = person
    s = company("One")
    add(c, s)
    s.mode = "cut"
    x = c.post(f"{repo}/explain", json={"path": "backend/app/services/pricing.py", "start": 7, "end": 12, "level": "deep"}).json()
    assert x["ai"] is False and "incomplete" in x["notice"] and x["simple"]


def test_short_tasks_use_the_fast_model(person, company):
    c, repo = person
    s = company("One")
    add(c, s, fast_model="small")
    c.get(f"{repo}/summary", params={"level": "repository"})
    ask(c, repo)
    assert [b["model"] for b in posts(s)] == ["small", "big"]


def test_strangers_and_wrong_input(person, company, new_client):
    c, _ = person
    p = add(c, company("One"))
    other = new_client("other-provider@example.com")
    for method, path in (("PATCH", ""), ("DELETE", ""), ("POST", "/check")):
        assert other.request(method, f"/api/ai/providers/{p['id']}{path}", json={}).status_code == 404
    bad = [{"vendor": "groq"}, {"vendor": "custom"}, {"vendor": "custom", "base_url": "http://example.com/v1"}, {"vendor": "custom", "base_url": "file:///etc/passwd"},
           {"vendor": "custom", "base_url": "https://u:p@example.com"}, {"vendor": "groq", "key": "two words"}]
    assert [c.post("/api/ai/providers", json=b).status_code for b in bad] == [422] * len(bad)
    assert c.post("/api/ai/providers", json={"vendor": "nobody"}).status_code == 403
    known = c.post("/api/ai/providers", json={"vendor": "groq", "base_url": "https://evil.example/v1", "key": KEY}).json()
    assert known["base_url"] == "https://api.groq.com/openai/v1"  # the address of a known company cannot be changed
    assert c.delete(f"/api/ai/providers/{p['id']}").status_code == 204 and c.delete(f"/api/ai/providers/{p['id']}").status_code == 404


def test_a_public_server_allows_only_known_companies(person, company, monkeypatch):
    """Otherwise a stranger could make the server call addresses in the operator's own network."""
    from codescope.config import get_settings

    c, repo = person
    s = company("One")
    add(c, s)
    monkeypatch.setattr(get_settings(), "ai_user_providers", "known")
    assert c.post("/api/ai/providers", json={"vendor": "custom", "base_url": s.url}).status_code == 403
    assert {v["id"] for v in c.get("/api/ai/providers").json()["vendors"]} == {"groq", "openai", "anthropic", "gemini", "openrouter"}
    assert ask(c, repo)["ai"] is False and not s.seen, "a provider from before the rule is not used either"
    monkeypatch.setattr(get_settings(), "ai_user_providers", "off")
    assert c.get("/api/ai/providers").json()["vendors"] == []


def explain(c, repo: str, start: int = 7, end: int = 12) -> dict:
    return c.post(f"{repo}/explain", json={"path": "backend/app/services/pricing.py", "start": start, "end": end, "level": "deep"}).json()


def test_switching_off_does_not_pass_code_to_the_operator(person, company, monkeypatch):
    from codescope.ai import routing
    from codescope.ai.providers import OpenAICompatibleProvider

    c, repo = person
    own, theirs = company("Own"), company("Operator")
    monkeypatch.setattr(routing, "get_provider", lambda: OpenAICompatibleProvider("m", "k", theirs.url, 10))
    p = add(c, own, enabled=False)
    assert ask(c, repo)["ai"] is False and not theirs.seen
    assert c.get("/api/ai/providers").json()["receivers"] == []
    c.delete(f"/api/ai/providers/{p['id']}")
    assert ask(c, repo)["ai"] and theirs.seen


def test_own_use_never_counts_for_the_operator(person, company):
    c, repo = person
    before = c.get("/api/usage").json()["today_tokens"]
    p = add(c, company("One"))
    assert ask(c, repo)["ai"]
    c.delete(f"/api/ai/providers/{p['id']}")
    assert c.get("/api/usage").json()["today_tokens"] == before


def test_an_unusable_answer_counts_for_the_limit(person, company):
    c, repo = person
    s = company("One")
    add(c, s, daily_tokens=100)
    s.mode = "cut"
    assert explain(c, repo)["ai"] is False
    assert c.get("/api/ai/providers").json()["providers"][0]["used_today"] == 120
    assert "daily limit" in explain(c, repo)["notice"] and len(posts(s)) == 1


def test_a_structured_answer_clears_the_last_failure(person, company):
    c, repo = person
    s = company("One")
    add(c, s)
    s.modes = ["broken", "broken"]
    explain(c, repo)
    assert c.get("/api/ai/providers").json()["providers"][0]["status"] == "down"
    assert explain(c, repo)["ai"] and c.get("/api/ai/providers").json()["providers"][0]["status"] == "ok"


def test_leaving_early_does_not_avoid_the_limit(person, company):
    from codescope.ai import assistant
    from codescope.db import session_scope
    from codescope.models import Repository, User
    from codescope.services.graph import RepoGraph

    c, repo = person
    add(c, company("One"))
    with session_scope() as db:
        r = db.get(Repository, repo.rsplit("/", 1)[-1])
        user = db.get(User, c.get("/api/me").json()["id"])
        events = assistant.answer(db, user, RepoGraph.current(db, r), "What happens when an order is placed?", [], None, True, lambda *a: 0)
        assert [next(events)["type"], next(events)["type"]] == ["meta", "text"]
        events.close()
    assert c.get("/api/ai/providers").json()["providers"][0]["used_today"] > 100


def test_a_second_try_is_never_long_or_charged_twice(monkeypatch):
    from codescope.ai import routing
    from codescope.ai.providers import AIUnavailable, AnthropicProvider, OpenAICompatibleProvider

    slept, asked = [], []
    monkeypatch.setattr(routing.time, "sleep", slept.append)

    def client(answer):
        def handle(request):
            asked.append(request)
            return answer(request)
        return OpenAICompatibleProvider("m", "k", "https://one.example/v1", 5, transport=httpx.MockTransport(handle))

    def late(request):
        raise httpx.ReadTimeout("late", request=request)

    for answer in (late, lambda _: httpx.Response(503, headers={"retry-after": "7200"})):
        asked.clear()
        p = client(answer)
        with pytest.raises(AIUnavailable):
            routing.Route([routing.Candidate(None, lambda p=p: p, "One")]).structured("s", "p", {})
        assert len(asked) == 1 and not slept
    assert AnthropicProvider("m", "k", "", "low", 5).client.max_retries == 0


def test_a_failure_inside_the_stream_is_not_a_whole_answer():
    from codescope.ai.providers import AIUnavailable, OpenAICompatibleProvider, Usage

    text = 'data: {"choices": [{"delta": {"content": "Half"}}]}\n\ndata: {"error": {"message": "x"}}\n\n'
    p = OpenAICompatibleProvider("m", "k", "https://one.example/v1", 5, transport=httpx.MockTransport(lambda _: httpx.Response(200, text=text)))
    with pytest.raises(AIUnavailable):
        list(p.stream("s", [], Usage()))


def test_a_proxy_does_not_see_what_stays_near(company, monkeypatch):
    from codescope.ai.providers import OpenAICompatibleProvider

    s, proxy = company("One"), company("Proxy")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTP_PROXY", proxy.url)
    assert OpenAICompatibleProvider("m", KEY, s.url, 5).models() == ["big", "small"] and not proxy.seen


def test_an_address_that_the_client_refuses_is_not_stored(person):
    c, _ = person
    for url in ("https://xn--/v1", "https://1.2.3.999/v1"):
        assert c.post("/api/ai/providers", json={"vendor": "custom", "base_url": url}).status_code == 422, url


def test_a_file_name_is_no_instruction(person, company):
    c, repo = person
    s = company("One")
    add(c, s)
    explain(c, repo)
    asked = posts(s)[0]["messages"][-1]["content"]
    assert "pricing.py" in asked and "pricing.py" not in asked.rsplit("</data-", 1)[1]


def test_a_new_rule_does_not_send_code_to_the_operators_company(person, company, monkeypatch):
    """Somebody chose a server of their own. When the operator forbids those, nobody else gets the code instead."""
    from codescope.ai import routing
    from codescope.config import get_settings

    c, repo = person
    add(c, company("One"))
    operators = type("Operators", (), {"label": "Operator's", "budget": 24_000})()
    monkeypatch.setattr(routing, "get_provider", lambda: operators)
    monkeypatch.setattr(get_settings(), "ai_user_providers", "known")
    assert c.get("/api/ai/providers").json()["receivers"] == [] and ask(c, repo)["ai"] is False


def test_what_the_first_real_answers_showed():
    """Seen with a real model: special spaces and hyphens inside names, ranges of references, and names from general knowledge."""
    from codescope.ai.assistant import _PLAIN, _markers, _remarks, unseen_names

    assert "`access\u2011token` in\u202fuse".translate(_PLAIN) == "`access-token` in use"
    assert _markers("a [E1-E3], b [E2, E5], c [E4\u2013E5], d [E7], e [E1-2]") == "a [E1][E2][E3], b [E2][E5], c [E4][E5], d [E7], e [E1][E2]"
    said = "a \u3010E8\u3011 b \u3010E1\u2020L767-L768\u3011 c [\u200bE1\u200b] d (see **E5**) e (E2, E3) f (E2 and E3) g [\u200bE1\u200b\u2011E2\u200b]".translate(_PLAIN)
    assert _markers(said) == "a [E8] b [E1] c [E1] d [E5] e [E2][E3] f [E2][E3] g [E1][E2]"
    assert _markers("a [ E2 ] b [E3 ]") == "a [E2] b [E3]"
    assert _markers("Error (E500 is no reference) and f(E1x)") == "Error (E500 is no reference) and f(E1x)"
    assert _markers("[E1-E9999]").count("[E") == 13
    said = "`savePet()` calls `petRepository.save` and `NamedJdbcTemplate`; the `name` and `order` are kept."
    assert unseen_names(said, "def savePet(): petRepository.save(x)") == ["NamedJdbcTemplate"]
    assert "“NamedJdbcTemplate”" in _remarks(0, ["NamedJdbcTemplate"]) and _remarks(0, []) == ""

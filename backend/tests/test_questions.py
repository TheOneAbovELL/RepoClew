"""The steps from a question to a checked answer, each on its own, and questions whose right answers are known.

Here only questions about the bundled sample and small repositories run. The set in questions.jsonl also covers
public repositories: ``uv run python scripts/ask_questions.py <folder with archives>`` runs all of it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import SAMPLE, import_zip
from test_api import ask

from codescope.ai import question as Q
from codescope.ai.vocabulary import forms, root, spoken, stem

QUESTIONS = [json.loads(x) for x in (Path(__file__).parent / "questions.jsonl").read_text("utf-8").splitlines() if x.strip()]


@contextmanager
def graph_of(repo: dict) -> Iterator:
    from codescope.db import session_scope
    from codescope.models import Repository
    from codescope.services.graph import RepoGraph

    with session_scope() as db:
        yield RepoGraph.current(db, db.get(Repository, repo["id"]))


def reply(repo: dict, question: str, previous=None, asked=None):
    from codescope.ai.pipeline import respond

    with graph_of(repo) as g:
        return respond(g, question, None, previous, asked)


# ---- understanding -------------------------------------------------------------------------------
@pytest.mark.parametrize(("text", "intents"), [
    ("What does place_order do?", ["what"]), ("How does authentication work?", ["how"]), ("Where is charge_card defined?", ["where"]), ("Who calls charge_card?", ["callers"]), ("Why does create_order return a 409?", ["why"]),
    ("What breaks if I change order_total?", ["impact"]), ("Can I remove bulk_discount?", ["impact"]), ("What happens when the server starts?", ["start"]), ("What happens when a customer signs in?", ["flow"]),
    ("Which endpoints need a signed-in user?", ["protected"]), ("What runs before create_order?", ["before"]), ("Is read_order protected?", ["before"]), ("Who is allowed to open /admin?", ["before"]),
    ("How does login reach the database layer?", ["path"]), ("What is the difference between a and b?", ["compare"]), ("What changed since the last version?", ["versions"]), ("Which classes extend Base?", ["listing"]), ("List all API endpoints", ["endpoints"]),
    ("Where is the stock of a book changed?", ["changes"]), ("What data is stored?", ["stored"]), ("Which environment variables does it need?", ["settings"]), ("What is the architecture of this app?", ["architecture"]),
    ("What does this project do? I am new to programming.", ["overview"]), ("What does verify_password do and who calls it?", ["what", "callers"]), ("Where is Book defined and where is it used?", ["where", "callers"]),
    ("What is the application context?", ["what"]), ("Where does the test client keep cookies?", ["where"]), ("payments", ["topic"]), ("Is order_total tested?", ["tested"]), ("Which tests should I run if I change order_total?", ["tested"]), ("Where are the tests?", ["tests"]),
    ("What starts first?", ["start"])])
def test_the_intent_is_read_from_the_question(text, intents):
    assert [c.intent for c in Q.understand(text).clauses] == intents


def test_what_an_intent_is_about_is_taken_from_its_place():
    assert Q.read_clause("How does the Cart component reach charge_card?").about == ("Cart component", "charge_card")
    assert Q.read_clause("What is the difference between res.send and res.json?").about == ("res.send", "res.json")
    c = Q.read_clause("Which types implement the Matcher trait?")
    assert c.relation == "implements" and c.about == ("Matcher trait",)


def test_the_reader_and_the_filters_are_recognised():
    q = Q.understand("Explain in simple words how payments work")
    assert q.beginner and "simple" not in q.clauses[0].text
    q = Q.understand('lang:python path:src/ kind:class what handles errors calls:"save"')
    assert q.filters == {"lang": "python", "path": "src/", "kind": "class", "calls": "save"} and q.clauses[0].text == "what handles errors"


def test_settings_are_told_from_other_names():
    assert Q.settings_in("Where is STRIPE_API_KEY used?") == ["STRIPE_API_KEY"]
    assert Q.settings_in('Where is the setting "trust proxy" used?') == ["trust proxy"]
    assert Q.settings_in("What does the class HTTP do?") == [] and Q.settings_in('What does "send" do?') == []


# ---- words ----------------------------------------------------------------------------------------
def test_forms_of_a_word_that_programmers_use():
    assert "config" in forms(stem("configuration")) and "auth" in forms(stem("authentication"))
    assert root(stem("validation")) == root(stem("validator")) == root(stem("validate")) and root(stem("registered")) == root(stem("registration"))
    assert "login" in spoken("What happens when a customer signs in?") and "checkout" in spoken("the check out button") and spoken("print it") == "print it"


@pytest.fixture(scope="module")
def words(client):
    return import_zip(client, {
        "app/config.py": '"""Settings."""\n\n\ndef from_pyfile(path):\n    """Update the values from a Python file."""\n    return path\n\n\ndef from_envvar(name):\n    """Update the values from an environment variable."""\n    return name\n',
        "app/tag.py": "def to_python(x):\n    return x\n\n\ndef to_json(x):\n    return x\n",
        "app/reply.py": 'def jsonp(obj):\n    """Send JSON with a callback around it."""\n    return obj\n\n\ndef json(obj):\n    """Send JSON."""\n    return obj\n',
        "app/collectstatic.py": 'def run_it():\n    """Bring all of them to one place."""\n    return 1\n',
        "locale/a.json": json.dumps({f"python file message {i}": "x" for i in range(50)}),
        "tests/test_config.py": 'def test_python_file():\n    """Python file, Python file."""\n    assert True\n'}, "words")


@pytest.mark.parametrize(("question", "name"), [("How does it load configuration from a Python file?", "from_pyfile"), ("How does JSON with a callback get produced?", "jsonp"), ("How are static files collected?", "run_it"), ("Where are environment variables read?", "from_envvar")])
def test_the_best_match_covers_the_question(client, words, question, name):
    from codescope.ai.retrieval import Retriever

    with graph_of(words) as g:
        hits = Retriever(g).search(question)
        assert hits[0].symbol.name == name, [(h.symbol.name, round(h.score, 2)) for h in hits[:4]]
        assert all(g.file_by_id(h.symbol.file_id).language != "json" for h in hits)  # data files do not crowd out code


def test_filters_narrow_the_search(client, bookshop):
    def names(q):
        r = client.get(f"/api/repositories/{bookshop['id']}/search", params={"q": q, "mode": "meaning"})
        return {(s["name"], s["path"].rsplit(".", 1)[-1]) for s in r.json()["symbols"]}

    assert {x for _, x in names("lang:typescript books")} == {"ts"} and ("list_books", "py") in names("path:routes books")
    assert {n for n, _ in names("calls:charge_card")} == {"place_order"} and names("kind:class path:models.py order") <= {(n, "py") for n in ("Order", "OrderItem", "Customer", "Book")}
    assert names("calls:nothing_here") == set()


# ---- the word index -------------------------------------------------------------------------------------
def test_the_word_index_is_made_by_the_import(client, monkeypatch):
    from codescope.ai import retrieval, wordindex
    from codescope.storage import get_storage

    repo = import_zip(client, {"a.py": 'def send_parcel():\n    """Send a parcel to its buyer."""\n    return 1\n'}, "indexed")
    key = f"{repo['id']}/{repo['version']['id']}/words.npz"
    good = get_storage().get(key)
    made = []
    real = wordindex.build
    monkeypatch.setattr(wordindex, "build", lambda v, before=None: made.append(v) or real(v, before))
    retrieval._cache.clear()
    assert "`send_parcel`" in reply(repo, "How are parcels sent?").text and made == []
    for damaged in (b"not an archive", good[: len(good) // 2]):  # it is made again, and the answer is the same
        get_storage().put(key, damaged)
        retrieval._cache.clear()
        made.clear()
        assert "`send_parcel`" in reply(repo, "How are parcels sent?").text and made == [repo["version"]["id"]] and get_storage().get(key) != damaged


def test_an_empty_repository_has_an_index(client):
    repo = import_zip(client, {"README.md": "# Nothing\n\nThere is no code here yet, only this text.\n"}, "bare")
    assert reply(repo, "How are parcels sent?").text and reply(repo, "What does this project do?").text


# ---- walking the graph -------------------------------------------------------------------------------
def test_a_path_is_found_and_its_guesses_are_marked(client, bookshop):
    from codescope.ai import traverse

    with graph_of(bookshop) as g:
        way = traverse.path_between(g, traverse.inside(g, g.find("Cart")[0]), [g.find("charge_card")[0].id])
        assert [g.symbol(h.dst).name for h in way.hops if h.edge is not None][-3:] == ["create_order", "place_order", "charge_card"]
        assert [h.certainty for h in way.hops if h.edge is not None and h.edge.kind == "requests"] == ["inferred"]
        none = traverse.path_between(g, [g.find("login")[0].id], [g.find("bulk_discount")[0].id])
        assert none.hops == [] and none.complete


def test_a_search_that_stops_at_its_limit_says_so(client, monkeypatch):
    from codescope.ai import traverse

    body = "".join(f"def f{i}():\n    return f{i + 1}()\n\n\n" for i in range(30)) + "def f30():\n    return 1\n"
    repo = import_zip(client, {"chain.py": body}, "chain")
    monkeypatch.setattr(traverse, "MAX_DEPTH", 5)
    a = reply(repo, "How does f0 reach f30?")
    assert "stopped at its limit" in a.text and "All calls" not in a.text


def test_a_name_in_two_places_is_explained(client):
    repo = import_zip(client, {"a/first.py": 'def convert(x):\n    """Turn it into text."""\n    return str(x)\n\n\ndef use():\n    return convert(1)\n', "b/second.py": 'def convert(x):\n    """Turn it into a number."""\n    return int(x)\n'}, "twice")
    a = reply(repo, "What does convert do?")
    assert "`a/first.py`" in a.text and "The same name is also defined in" in a.text and "`b/second.py`" in a.text
    b = reply(repo, "What is the difference between convert in first and in second?")
    assert "Turn it into text" in b.text and "Turn it into a number" in b.text


# ---- configuration, containers, tests, checks ------------------------------------------------------------------
@pytest.fixture(scope="module")
def service(client):
    return import_zip(client, {
        "docker-compose.yml": "services:\n  db:\n    image: postgres:16\n  api:\n    build: ./api\n    depends_on:\n      - db\n    environment:\n      DATABASE_URL: postgres://db/x\n    ports:\n      - '8000:8000'\n",
        "api/Dockerfile": 'FROM python:3.12\nCOPY . .\nCMD ["python", "main.py"]\n',
        "api/main.py": 'import os\n\nfrom rates import rate\n\n\ndef database_url():\n    """Where the data lives."""\n    return os.environ["DATABASE_URL"]\n\n\ndef secret():\n    return os.environ.get("HIDDEN_KEY")\n\n\nif __name__ == "__main__":\n    print(database_url(), rate(3))\n',
        "api/rates.py": "def rate(n):\n    if n >= 10:\n        return 0.15\n    elif n >= 5:\n        return 0.05\n    else:\n        return 0.0\n\n\ndef lonely():\n    return 1\n",
        "api/tests/test_rates.py": "from rates import rate\n\n\ndef check(n, want):\n    assert rate(n) == want\n\n\ndef test_many():\n    assert rate(10) == 0.15\n\n\ndef test_through_a_helper():\n    check(5, 0.05)\n"}, "service")


def test_a_setting_is_followed_from_its_file_to_its_reader(service):
    a = reply(service, "Where is DATABASE_URL used?")
    assert "`database_url`" in a.text.split("\n\n")[0] and "docker-compose.yml" in a.text and "not described" not in a.text
    b = reply(service, "Where is HIDDEN_KEY used?")
    assert "`secret`" in b.text and "No file in this repository describes it" in b.text
    c = reply(service, "Which environment variables does it need?")
    assert "`DATABASE_URL`" in c.text and re.search(r"`HIDDEN_KEY`.*not described in the repository", c.text)


def test_what_containers_start_and_wait_for(service, bookshop):
    a = reply(service, "What starts first, and what does it depend on?")
    assert re.search(r"`db` \[E\d+\] comes first", a.text) and re.search(r"`api` \[E\d+\] starts after `db`", a.text) and "`api/Dockerfile`" in a.text
    assert reply(bookshop, "Which services does Compose start?").text


def test_which_tests_reach_a_function(service):
    a = reply(service, "Which tests should I run if I change rate?")
    assert "`test_many`" in a.text and "**These tests call it themselves**" in a.text and "`test_through_a_helper`" in a.text and "**These tests reach it through a helper of the tests**" in a.text
    b = reply(service, "Is lonely tested?")
    assert "No test that calls" in b.text and "does not show that it is untested" in b.text and b.plan["missing"]


def test_checks_before_a_handler_and_their_absence(bookshop):
    a = reply(bookshop, "Is read_order protected?")
    assert "`current_customer`" in a.text and "`401`" in a.text and a.plan["intent"] == "before"
    b = reply(bookshop, "Who is allowed to call health?")
    assert b.plan["missing"] and "covered middleware, filters, injected dependencies and decorators" in b.text
    assert not re.search(r"unprotected|is open to|not protected", b.text)


# ---- what is not there --------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "said"), [
    ("Which emails are sent after an order?", "an e-mail library"), ("How do loyalty points work?", "“loyalty”"), ("How are push notifications sent?", "push service"), ("Where is the GraphQL schema defined?", "GraphQL library"),
    ("How does the Kafka consumer work?", "Kafka"), ("How are background jobs scheduled?", "job queue"), ("Why does it use Redis?", "Redis")])
def test_what_is_missing_is_named(bookshop, question, said):
    a = reply(bookshop, question)
    assert said in a.text and a.plan["missing"] and a.citations == []


def test_a_word_from_the_documentation_alone_is_no_feature(client):
    repo = import_zip(client, {"README.md": "# X\n\nX is a tool. It may use Kafka and telemetry one day.\n", "x.py": "def run_x():\n    return 1\n"}, "words-only")
    for q in ("How does the Kafka consumer work?", "How is telemetry collected?"):
        a = reply(repo, q)
        assert a.plan["missing"] and "not the program itself" in a.text and {c["path"] for c in a.citations} == {"README.md"}, q


# ---- checking ---------------------------------------------------------------------------------------------
def test_a_citation_has_to_hold_what_it_is_cited_for(bookshop):
    from codescope.ai.compose import Answer, finish

    with graph_of(bookshop) as g:
        a = Answer(g)
        good = a.cite("backend/app/services/pricing.py", 7, 12, "subtotal", proof="subtotal")
        bad = a.cite("backend/app/services/pricing.py", 1, 2, "charge_card", proof="charge_card")
        a.rows([f"`subtotal` {good} adds prices.", f"`charge_card` {bad} is here."])
        a.say(f"Both {bad} and {good}.")
        text, cites, dropped = finish(a)
        assert dropped == 1 and "charge_card" not in text and [c["title"] for c in cites] == ["subtotal"] and cites[0]["id"] == "E1"


def test_every_answer_cites_only_what_exists(bookshop):
    from codescope.ai.pipeline import respond

    with graph_of(bookshop) as g:
        for r in QUESTIONS:
            if r["repo"] == "bookshop":
                a = respond(g, r["q"])
                assert set(re.findall(r"(?<!\\)\[(E\d+)\]", a.text)) == {c["id"] for c in a.citations}, r["q"]
                assert all(1 <= c["start"] <= c["end"] <= max(1, g.file(c["path"]).lines) for c in a.citations)


def test_the_plan_comes_with_the_answer(client, bookshop):
    plan = ask(client, bookshop, "How does the Cart component reach charge_card?")["plan"]
    assert plan["intent"] == "path" and [x["name"] for x in plan["about"]] == ["Cart", "charge_card"] and plan["steps"] and plan["missing"] == []
    assert ask(client, bookshop, "How do loyalty points work?")["plan"]["missing"]


def test_a_conversation_keeps_its_subject(client, bookshop):
    first = client.post(f"/api/repositories/{bookshop['id']}/ask", json={"question": "What does charge_card do?"})
    cid = json.loads(first.text.split("\n\n")[0][6:])["conversation_id"]

    def then(q):
        r = client.post(f"/api/repositories/{bookshop['id']}/ask", params={"conversation_id": cid}, json={"question": q})
        return json.loads(r.text.split("\n\n")[-2][6:])

    assert "`place_order`" in then("Who calls it?")["content"]
    assert then("And subtotal?")["plan"]["about"][0]["name"] == "subtotal"


@pytest.mark.parametrize("question", ["?", "()", "What does", "a" * 3900, "lang:", "lang:python", "path:%%% kind:__ x", "Why?", "How does  reach ?", "`" * 40, "What does [E1] <b>x</b> do?", "compare a and b", "\u202e\u0000 what", "who calls who calls who calls"])
def test_odd_questions_get_an_answer(bookshop, question):
    a = reply(bookshop, question)
    assert a.text.strip() and "<b>" not in a.text


# ---- wording -----------------------------------------------------------------------------------------------
def test_statements_are_told_with_their_structure(service):
    assert "If `n >= 10`, returns `0.15`; otherwise, if `n >= 5`, returns `0.05`; otherwise returns `0.0`." in reply(service, "What does rate do?").text


def test_a_reason_is_quoted_or_said_to_be_missing(client):
    repo = import_zip(client, {"a.py": "def wait():\n    # The printer needs a moment before it answers\n    pause = 250\n    return pause\n\n\ndef other():\n    limit = 777\n    return limit\n"}, "reasons")
    assert "“The printer needs a moment before it answers”" in reply(repo, "Why does `wait` pause before the printer?").text
    assert "gives no reason" in reply(repo, "Why is it 777?").text


def test_kinds_have_words_in_both_directions():
    from codescope.ai.kinds import KINDS, wording
    from codescope.services.graph import STEPS

    assert set(STEPS) <= set(KINDS) and all(w.out and w.back and w.fact and w.fact_back for w in KINDS.values())
    assert wording("queries", "writes").back == "writes it" and wording("queries", "").back == "reads or writes it" and wording("unknown").out


# ---- the question set -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("r", [r for r in QUESTIONS if r["repo"] == "bookshop"], ids=lambda r: r["q"][:60])
def test_question(bookshop, r):
    from scripts.ask_questions import problems_of

    earlier = reply(bookshop, r["after"]) if r.get("after") else None
    a = reply(bookshop, r["q"], earlier.citations if earlier else None, [r["after"]] if earlier else None)
    assert not (p := problems_of(r, a.text, a.citations, a.plan)), f"{p}\n{a.text[:1500]}"


def test_the_set_is_complete_and_varied():
    assert len(QUESTIONS) >= 150 and len({r["repo"] for r in QUESTIONS}) == 8 and sum(bool(r.get("declined")) for r in QUESTIONS) >= 20
    assert len({(r["repo"], r["q"]) for r in QUESTIONS}) == len(QUESTIONS) and SAMPLE.is_dir()


def test_a_member_in_a_question_about_a_path_is_an_end_of_it(client):
    """"res.show" names a function here. It must not be taken for a word to look up in the text."""
    repo = import_zip(client, {"lib/app.js": "const app = {};\napp.show = function show(x) {\n  return attempt(x);\n};\nfunction attempt(x) {\n  return x;\n}\nmodule.exports = app;\n", "lib/res.js": "const res = {};\nres.show = function show(x) {\n  const app = this.req.app;\n  return app.show(x);\n};\nmodule.exports = res;\n"}, "members")
    a = reply(repo, "How does res.show get to attempt?")
    assert a.plan["intent"] == "path" and "reaches `attempt`" in a.text and "lib/res.js" in {c["path"] for c in a.citations}


# ---- addresses that the source does not settle -----------------------------------------------------------------
@pytest.fixture(scope="module")
def unsure(client):
    router = "const router = require('express').Router();\nfunction show(req, res) {\n  res.send('x');\n}\nrouter.get('/parcels/:id', show);\nmodule.exports = router;\n"
    app = "const express = require('express');\nconst app = express();\nfunction health(req, res) {\n  res.send('ok');\n}\napp.get('/health', health);\napp.listen(3000);\n"
    return import_zip(client, {"package.json": '{"name": "p", "dependencies": {"express": "4"}}', "routes/parcels.js": router, "app.js": app}, "unsure")


@pytest.mark.parametrize("question", ["List all API endpoints", "What does show do?", "Who calls show?", "What happens when GET /parcels/:id is requested?", "What runs before show?", "Which endpoints need a login?", "What breaks if I change show?", "What does parcels.js contain?"])
def test_an_uncertain_address_is_never_shown_without_its_doubt(unsure, question):
    with graph_of(unsure) as g:
        doubt = {e.path: e.doubt for e in g.endpoints_of()}
    assert doubt["/parcels/{id}"] and not doubt["/health"]
    a = reply(unsure, question)
    assert "`show`" in a.text or question == "Which endpoints need a login?" and "2 endpoints" in a.text
    for m in re.finditer(r"\*\*GET /parcels/\{id\}\*\*", a.text):
        assert "not certain" in a.text[m.end():m.end() + 25] or f"{doubt['/parcels/{id}'][:20]}" in a.text, a.text
    assert "**GET /health** (address" not in a.text


def test_only_the_end_of_an_address_may_match(unsure):
    a = reply(unsure, "What happens when GET /api/v2/parcels/:id is requested?")
    assert "`show`" in a.text and "Only the end of `/api/v2/parcels/{id}` could be compared" in a.text and "not certain" in a.text
    b = reply(unsure, "What happens when GET /health is requested?")
    assert "`health`" in b.text and "not certain" not in b.text and "Only the end" not in b.text


def test_summaries_and_explanations_say_the_doubt(client, unsure):
    r = client.get(f"/api/repositories/{unsure['id']}/summary", params={"level": "file", "key": "routes/parcels.js"}).json()
    assert any("/parcels/{id} (address not certain)" in f["text"] for f in r["facts"])

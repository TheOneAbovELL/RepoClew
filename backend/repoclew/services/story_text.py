"""The parts that every story is built from: points, steps, and the wording of facts for each level."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..intel import glossary, naming
from ..intel.explain import code as quoted
from ..intel.explain import join, sentence, words
from ..intel.texts import say

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")
KEYS = ("what", "why", "how", "where", "whatif")
MOST = {"beginner": 3, "learner": 5, "intermediate": 6, "advanced": 6, "deep": 6}  # points in one section
MOST_STEPS = {"beginner": 7, "learner": 9, "intermediate": 12, "advanced": 12, "deep": 14}
STATUS = {"400": say("story_text.the-request-was-not-understood"), "401": say("story_text.please-sign-in-first"), "402": say("story_text.the-payment-did-not-work"), "403": say("story_text.you-may-not-do-this"), "404": say("story_text.this-does-not-exist"), "409": say("story_text.this-cannot-be-done-right-now"), "410": say("story_text.this-no-longer-exists"), "422": say("story_text.something-in-the-form-is-not"), "429": say("story_text.too-many-requests"),
          "500": say("story_text.something-went-wrong-on-the-server"), "502": say("story_text.another-service-gave-no-usable-answer"), "503": say("story_text.the-service-is-not-available-right")}
DOES = {"onClick": "clicks", "onSubmit": "sends a form", "onChange": "changes a field", "onInput": "types something", "onKeyDown": "presses a key", "click": "clicks", "submit": "sends a form", "change": "changes a field"}
VERB_OF = {"GET": "asks for", "POST": say("story_text.sends-something-to"), "PUT": say("story_text.changes-what-is-at"), "PATCH": say("story_text.changes-what-is-at"), "DELETE": say("story_text.deletes-what-is-at")}
_FILLER = {"the", "a", "an", "it", "is", "to", "of", "and", "in", "that", "this", "for", "on", "as", "with", "by", "are", "be", "or"}


def code(text: str, limit: int = 200) -> str:
    """A name or a path is shown whole: half a path cannot be opened."""
    return quoted(text, limit)


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if w not in _FILLER}


def same(a: str, b: str) -> bool:
    """Whether two texts say the same: most words of the shorter one stand in the other."""
    x, y = tokens(a), tokens(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.8 and abs(len(x) - len(y)) <= max(3, 0.5 * min(len(x), len(y)))


def point(text: str, path: str = "", line: int = 1, certainty: str = "verified", source: str = "code") -> dict:
    return {"text": sentence(text), "path": path, "line": max(1, line or 1), "certainty": certainty, "source": source}


def many(n: int, one: str, more: str = "") -> str:
    return f"{n} {one}" if n == 1 else f"{n:,} {more or one + 's'}"


def names(rows: list[str], most: int = 3) -> str:
    seen = list(dict.fromkeys(rows))
    return join([code(x, 200) for x in seen[:most]]) + (say("story_text.and-more", len(seen) - most) if len(seen) > most else "")


def low(text: str) -> str:
    """A sentence inside another one: without its capital letter and its full stop."""
    t = text.strip().rstrip(".")
    return t if re.match(r"[A-Z]{2}|[A-Z]\w*[A-Z]|`|I\b", t) else t[:1].lower() + t[1:]


def apart(name: str) -> str:
    """handleHTTPRequest -> handle_HTTP_Request, so that the words in it can be read."""
    return re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name))


def titled(name: str) -> str:
    said = words(apart(name)).strip()
    return said[:1].upper() + said[1:] if said else name


def spoken(name: str, kind: str = "") -> str:
    """`card_token` for someone who does not read code: card token. Empty for a name that tells nothing."""
    plain = re.sub(r"[^\w]+", " ", name).strip()
    if len(plain) <= 2 and plain != "id" and plain != "db" or not re.search(r"(?i)[aeiouy]", plain) and plain.lower() not in ("db", "ctx"):
        kind = re.sub(r"<.*|\[.*|^.*[.:&*]", "", kind)
        plain = kind if len(kind) > 3 else ""
    said = words(apart(plain)).strip()
    return {"db": "the database", "req": "the request", "res": "the answer", "resp": "the answer", "ctx": "the situation", "id": say("story_text.a-number-that-identifies-it"), "args": "further values", "kwargs": say("story_text.further-named-values")}.get(said, f"the {said}" if said else "")


def error_words(kind: str, about: dict) -> str:
    """A type of error for everyone: its description when there is one, otherwise its name."""
    if re.search(r"\b(is|are|was|were|has|have|had|can|could|cannot|does|did|do|fails?|failed|exceeds?|happens?|occurs?|exists?)\b", about.get("said", "")) and not re.match(r"(?i)(an? |the )?(exceptions?|errors?|base|raised|thrown|signals?|indicates?)\b", about["said"]):
        return low(about["said"])
    plain = re.sub(r"(error|exception|failure)$", "", words(kind.split(".")[-1])).strip()
    known = {"value": say("story_text.a-value-is-not-acceptable"), "type": say("story_text.something-of-the-wrong-kind-was"), "key": say("story_text.an-entry-is-missing"), "index": say("story_text.a-position-does-not-exist"), "file not found": say("story_text.a-file-is-missing"), "runtime": say("story_text.something-unexpected-happens"), "not implemented": say("story_text.this-part-has-not-been-written"),
             "permission": say("story_text.it-is-not-allowed"), "timeout": say("story_text.it-takes-too-long"), "io": say("story_text.reading-or-writing-fails"), "os": say("story_text.the-computer-refuses"), "attribute": say("story_text.something-is-missing"), "lookup": say("story_text.something-cannot-be-found"), "import": say("story_text.a-needed-part-is-missing"), "panic": say("story_text.something-happens-that-was-never-meant"), "http": say("story_text.the-request-cannot-be-answered"), "": say("story_text.something-goes-wrong")}
    return known.get(plain, f"there is a problem of the kind “{plain}”")


def unnamed(said: str, name: str) -> str:
    """Go comments begin with the name: "Render writes the page" says what it does in its second word."""
    m = re.match(rf"`?{re.escape(name)}`?(?:\(\))?\s+(?=[a-z]+\b)", said)
    return said[m.end():] if m and not re.match(r"(is|are|was|has|holds)\b", said[m.end():]) else said


def says(row: dict, plain: bool = False) -> tuple[str, str, str]:
    """(what a piece of code does, certainty, source), so that its name can stand in front. ``row`` has ``name`` and ``said``."""
    name = "it" if plain else code(row["name"])
    if row.get("said"):
        told = naming.clause(unnamed(row["said"], row["name"]).split(". ")[0])
        return (f"{name} {told}" if told else f"{name}: {low(row['said'])}" if not plain else ""), "verified", "documentation"
    read = naming.read(apart(row["name"]))
    return (f"{name} {low(read)}" if read else "", "inferred", "code")


def trigger(flow: dict, level: str) -> tuple[str, str]:
    """(short title, sentence) for what sets a flow in motion."""
    kind, label = flow["kind"], (flow["steps"][0]["label"] if flow.get("steps") else "")
    if kind == "endpoint" and flow["addresses"]:
        a = flow["addresses"][0]
        where = f"{a['method']} {a['path']}"
        if level == "beginner":
            return "A request arrives", say("story_text.someone-the-address", VERB_OF.get(a['method'], 'uses'), code(a['path']))
        return where, say("story_text.a-request-arrives-at", a['method'], code(a['path']))
    if kind == "action":
        did = DOES.get(label, "does something on the page")
        return say("story_text.someone", did), say("story_text.someone-2", did) + ("" if level == "beginner" or not label else f" ({code(label)})")
    if kind == "command":
        return say("story_text.a-command-is-typed"), say("story_text.someone-runs-the-command", code(label)) if label else say("story_text.someone-runs-a-command")
    if kind == "event":
        return say("story_text.something-happens"), say("story_text.the-event-happens", code(label)) if label else say("story_text.an-event-happens")
    if kind == "start":
        return say("story_text.the-program-starts"), say("story_text.the-program-starts-2")
    name = (flow.get("symbol") or {}).get("name", "")
    return say("story_text.another-program-asks"), say("story_text.a-program-that-uses-this-code", code(name) if name else say("story_text.it"))


@dataclass
class Story:
    """Collects what is told and refuses what was said before."""

    level: str
    subject: dict
    short: str = ""
    points: dict[str, list[dict]] = field(default_factory=lambda: {k: [] for k in KEYS})
    steps: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    next: list[dict] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    terms: list[dict] = field(default_factory=list)
    flow: list[dict] = field(default_factory=list)  # all steps of the main flow, to say what leads where

    @property
    def easy(self) -> bool:
        return self.level == "beginner"

    def add(self, key: str, text: str, path: str = "", line: int = 1, certainty: str = "verified", source: str = "code") -> bool:
        if not text or len(self.points[key]) >= MOST[self.level]:
            return False
        if same(text, self.short) or any(same(text, p["text"]) for rows in self.points.values() for p in rows):
            return False
        self.points[key].append(point(text, path, line, certainty, source))
        return True

    def ask(self, text: str, kind: str, symbol_id: int | None = None, path: str = "") -> None:
        if len(self.questions) < 7 and all(q["text"] != text for q in self.questions):
            self.questions.append({"text": text, "kind": kind, "symbol_id": symbol_id, "path": path})

    def go(self, title: str, why: str, path: str, symbol: dict | None = None) -> None:
        if len(self.next) < 4 and all((x["path"], x["title"]) != (path, title) for x in self.next) and (path, (symbol or {}).get("id")) != (self.subject["path"], self.subject["symbol"].get("id")):
            self.next.append({"title": title, "why": sentence(why), "path": path, "symbol": symbol or {}})

    def step(self, title: str, text: str, stage: str, path: str, line: int, symbol: dict | None = None, certainty: str = "verified") -> None:
        if len(self.steps) < MOST_STEPS[self.level] and all((x["path"], x["line"], x["title"]) != (path, line, title) for x in self.steps):
            self.steps.append({"title": title, "text": sentence(text), "stage": stage, "path": path, "line": max(1, line or 1), "symbol": symbol or {}, "certainty": certainty})

    def missing(self, text: str) -> None:
        if text and text not in self.unknown and len(self.unknown) < 5:
            self.unknown.append(sentence(text))

    def explain_words(self) -> None:
        """Words of the trade that occur in the texts, for readers who may not know them."""
        if self.level not in ("beginner", "learner"):
            return
        texts = [self.short, *(p["text"] for k in KEYS for p in self.points[k]), *(x for s in self.steps for x in (s["title"], s["text"]))]
        have = {t["term"].lower() for t in self.terms}
        for w in dict.fromkeys(w for t in texts for w in glossary.words_in(t)):
            if w.lower() not in have and len(self.terms) < (14 if self.easy else 8):
                self.terms.append({"term": w, "text": glossary.meaning(w)})

    def out(self, titles: dict[str, str]) -> dict:
        self.explain_words()
        return {"level": self.level, "subject": self.subject, "short": self.short, "sections": [{"key": k, "title": titles[k], "points": self.points[k]} for k in KEYS if self.points[k]],
                "steps": self.steps, "terms": self.terms, "questions": self.questions, "next": self.next, "unknown": self.unknown}


__all__ = ["DOES", "KEYS", "LEVELS", "STATUS", "Story", "apart", "code", "error_words", "low", "many", "names", "point", "same", "says", "spoken", "titled", "tokens", "trigger", "unnamed"]

"""The parts that every story is built from: points, steps, and the wording of facts for each level."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..intel import glossary, naming
from ..intel.explain import code as quoted
from ..intel.explain import join, sentence, words

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")
KEYS = ("what", "why", "how", "where", "whatif")
MOST = {"beginner": 3, "learner": 5, "intermediate": 6, "advanced": 6, "deep": 6}  # points in one section
MOST_STEPS = {"beginner": 7, "learner": 9, "intermediate": 12, "advanced": 12, "deep": 14}
STATUS = {"400": "the request was not understood", "401": "please sign in first", "402": "the payment did not work", "403": "you may not do this", "404": "this does not exist", "409": "this cannot be done right now", "410": "this no longer exists", "422": "something in the form is not right", "429": "too many requests",
          "500": "something went wrong on the server", "502": "another service gave no usable answer", "503": "the service is not available right now"}
DOES = {"onClick": "clicks", "onSubmit": "sends a form", "onChange": "changes a field", "onInput": "types something", "onKeyDown": "presses a key", "click": "clicks", "submit": "sends a form", "change": "changes a field"}
VERB_OF = {"GET": "asks for", "POST": "sends something to", "PUT": "changes what is at", "PATCH": "changes what is at", "DELETE": "deletes what is at"}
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
    return join([code(x, 200) for x in seen[:most]]) + (f" and {len(seen) - most} more" if len(seen) > most else "")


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
    return {"db": "the database", "req": "the request", "res": "the answer", "resp": "the answer", "ctx": "the situation", "id": "a number that identifies it", "args": "further values", "kwargs": "further named values"}.get(said, f"the {said}" if said else "")


def error_words(kind: str, about: dict) -> str:
    """A type of error for everyone: its description when there is one, otherwise its name."""
    if re.search(r"\b(is|are|was|were|has|have|had|can|could|cannot|does|did|do|fails?|failed|exceeds?|happens?|occurs?|exists?)\b", about.get("said", "")) and not re.match(r"(?i)(an? |the )?(exceptions?|errors?|base|raised|thrown|signals?|indicates?)\b", about["said"]):
        return low(about["said"])
    plain = re.sub(r"(error|exception|failure)$", "", words(kind.split(".")[-1])).strip()
    known = {"value": "a value is not acceptable", "type": "something of the wrong kind was given", "key": "an entry is missing", "index": "a position does not exist", "file not found": "a file is missing", "runtime": "something unexpected happens", "not implemented": "this part has not been written yet",
             "permission": "it is not allowed", "timeout": "it takes too long", "io": "reading or writing fails", "os": "the computer refuses", "attribute": "something is missing", "lookup": "something cannot be found", "import": "a needed part is missing", "panic": "something happens that was never meant to happen", "http": "the request cannot be answered", "": "something goes wrong"}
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
            return "A request arrives", f"someone {VERB_OF.get(a['method'], 'uses')} the address {code(a['path'])}"
        return where, f"a {a['method']} request arrives at {code(a['path'])}"
    if kind == "action":
        did = DOES.get(label, "does something on the page")
        return f"Someone {did}", f"someone {did}" + ("" if level == "beginner" or not label else f" ({code(label)})")
    if kind == "command":
        return "A command is typed", f"someone runs the command {code(label)}" if label else "someone runs a command"
    if kind == "event":
        return "Something happens", f"the event {code(label)} happens" if label else "an event happens"
    if kind == "start":
        return "The program starts", "the program starts"
    name = (flow.get("symbol") or {}).get("name", "")
    return "Another program asks", f"a program that uses this code calls {code(name) if name else 'it'}"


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

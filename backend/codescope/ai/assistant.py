"""The repository assistant.

With a provider: retrieve evidence, stream an answer, verify its references.
Without one: ``pipeline`` understands the question and answers it from the graph. Every
statement in that mode is read directly from the index, so it cannot invent code.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from sqlalchemy.orm import Session

from ..intel.explain import join
from ..models import Message, User
from ..services.graph import RepoGraph
from . import prompts
from .comprehension import STATIC_ENGINE, check_budget, record
from .pipeline import respond
from .providers import AIUnavailable, Usage
from .retrieval import Evidence, Retriever
from .routing import estimate, route


def static_answer(g: RepoGraph, question: str, selection: dict | None, previous: list[dict], asked: list[str] | None = None) -> tuple[str, list[dict], dict]:
    """(text, citations, plan) from the graph alone."""
    r = respond(g, question.strip(), selection, previous, asked)
    return r.text, r.citations, r.plan


def answer(db: Session, user: User, g: RepoGraph, question: str, history: list[Message], selection: dict | None, want_ai: bool, on_done: Callable[[str, list[dict], str], int]) -> Iterator[dict]:
    """Yield events for the client: meta, text, notice, done."""
    provider = route(db, user, g.repo) if want_ai else None
    previous = next((m.citations for m in reversed(history) if m.role == "assistant" and m.citations), [])
    found, found_cites, plan = static_answer(g, question, selection, previous, [m.content for m in history if m.role == "user"])
    notice = ""
    if provider is not None:
        system, about = prompts.ASK_SYSTEM, prompts.overview_text(g.v.overview, provider.budget)  # a third of the room at most
        msgs = _earlier(history, provider.budget)
        chars = prompts.room(provider.budget, system, about, question, found, *(m["content"] for m in msgs))
        evidence = prompts.fitting(_evidence(g, question, selection, found_cites, chars), chars)
        cites = [e.cite() for e in evidence]
        yield {"type": "meta", "engine": provider.label, "ai": True, "citations": cites}
        usage, parts, asked, uid, rid = Usage(), [], 0, user.id, g.repo.id
        try:
            check_budget(db, user.id, provider)
            db.commit()
            body = f"{about}\n\nWHAT STATIC ANALYSIS FOUND\n{found}\n\nEVIDENCE\n{prompts.evidence_text(evidence) or '(nothing relevant was found)'}"
            msgs.append({"role": "user", "content": f"{prompts.data_block(body)}\n\nQuestion: {question}"})
            asked = estimate(system + "".join(m["content"] for m in msgs))
            for t in provider.stream(system, msgs, usage):
                t = t.translate(_PLAIN)
                parts.append(t)
                yield {"type": "text", "text": t}
        except AIUnavailable as exc:
            notice = str(exc)
        except GeneratorExit:  # the reader went away: what was written is charged, so it counts
            record(db, uid, rid, "ask", provider.label, _guess(usage, asked, parts), provider=provider)
            db.commit()
            raise
        usage = _guess(usage, asked, parts)
        text = "".join(parts)
        if usage.input_tokens or usage.output_tokens:
            record(db, user.id, g.repo.id, "ask", provider.label, usage, provider=provider)
        if text.strip() and not notice:
            clean, used, removed = verify(g, text, cites)
            unseen = unseen_names(clean, body + question + "".join(m["content"] for m in msgs[:-1]))
            mid = on_done(clean, used, provider.label)
            told = plan | {"steps": [*plan.get("steps", []), f"Collected {len(cites)} pieces of source as evidence", f"{provider.label} worded the answer from it"]}
            yield {"type": "done", "id": mid, "content": clean, "citations": used, "engine": provider.label, "ai": True, "plan": told,
                   "notice": _remarks(removed, unseen)}
            return
        notice = (notice or "The AI provider sent an empty answer.") + " Answering from static analysis instead."
    record(db, user.id, g.repo.id, "ask", STATIC_ENGINE)
    mid = on_done(found, found_cites, STATIC_ENGINE)
    yield {"type": "done", "id": mid, "content": found, "citations": found_cites, "engine": STATIC_ENGINE, "ai": False, "notice": notice.strip(), "plan": plan}


def _guess(usage: Usage, asked: int, parts: list[str]) -> Usage:
    """The provider reports the use at the end. An answer that broke off is estimated."""
    return usage if usage.input_tokens or usage.output_tokens or not parts else Usage(asked, estimate("".join(parts)))


def _earlier(history: list[Message], budget: int) -> list[dict[str, str]]:
    """The conversation so far, the latest part of it where the provider takes little text."""
    left, out = min(24_000, budget * 3 // 5), []
    for m in reversed(history[-8:]):
        said = re.sub(r"\s*\[E\d+\]", "", m.content)[:6_000]
        if len(said) > left:
            break
        left -= len(said)
        out.append({"role": m.role, "content": said})
    out.reverse()
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _evidence(g: RepoGraph, question: str, selection: dict | None, cited: list[dict], chars: int) -> list[Evidence]:
    """The source behind the static answer under the same markers, and then what a search for the question adds."""
    out = []
    for c in cited:
        f = g.file(c["path"])
        a = max(1, c["start"] - 2) if c["end"] - c["start"] < 3 else c["start"]
        b = min(f.lines or 1, max(c["end"], a + 5), a + 39)
        out.append(Evidence(f.path, a, b, c["title"], g.lines(f, a, b), c["why"] or "named by the static analysis", c["symbol_id"], c["id"]))
    known, number = {(e.path, e.start) for e in out}, max((int(e.id[1:]) for e in out), default=0)
    for e in Retriever(g).gather(question, selection, min(26_000, chars)):
        if any(o.path == e.path and o.start <= e.start <= o.end for o in out) or (e.path, e.start) in known:
            continue
        number += 1
        e.id = f"E{number}"
        out.append(e)
    return out


# Some models write spaces and hyphens that only look like the usual ones. In names of code they break searching and copying.
_PLAIN = str.maketrans({0x202F: " ", 0x00A0: " ", 0x2009: " ", 0x200B: None, 0x2010: "-", 0x2011: "-", 0x3010: "[", 0x3011: "]", 0x200C: None, 0x2060: None, 0xFEFF: None})
_NAME = re.compile(r"(?=\w*[a-z])(?=\w*(?:_|[a-z][A-Z]))[A-Za-z_]\w{4,}")


def _remarks(removed: int, unseen: list[str]) -> str:
    out = [f"{removed} reference{'s' if removed != 1 else ''} to code that does not exist {'were' if removed != 1 else 'was'} removed."] if removed else []
    if unseen:
        out.append(f"The model was not shown {join([f'“{n}”' for n in unseen[:4]])}{f' and {len(unseen) - 4} more names' if len(unseen) > 4 else ''}, so check what it says about {'them' if len(unseen) > 1 else 'it'}.")
    return " ".join(out)


def unseen_names(text: str, shown: str) -> list[str]:
    """Names of code in an answer that were in nothing the model was given: remembered from elsewhere, or made up."""
    return [n for n in dict.fromkeys(m for quoted in re.findall(r"`([^`\n]+)`", text) for m in _NAME.findall(quoted)) if n not in shown]


def _markers(text: str) -> str:
    """Bring the ways in which models write references to one form: ``[E1, E2]``, ``[E1-E3]``, ``[E1†L7-L9]`` and ``(see E5)``."""
    text = re.sub(r"\[\s+(E\d[^\]\n]{0,40}?)\s*\]|\[(E\d[^\]\n]{0,40}?)\s+\]", lambda m: f"[{m[1] or m[2]}]", text)
    text = re.sub(r"\[(E\d+)\s*\u2020[^\]\n]{0,40}\]", r"[\1]", text)
    text = re.sub(r"\((?:see\s+|cf\.\s+)?\**((?:\[?E\d+\]?)(?:\s*(?:,|and|-)\s*\[?E\d+\]?)*)\**\)", lambda m: "[" + re.sub(r"\s*(?:,|and)\s*", ", ", re.sub(r"[\[\]]", "", m[1])) + "]", text)
    def each(m: re.Match) -> str:
        out: list[int] = []
        for a, b in re.findall(r"E(\d+)(?:\s*[-\u2013]\s*E?(\d+))?", m[0]):
            out += range(int(a), min(int(b), int(a) + 12) + 1) if b else [int(a)]
        return "".join(f"[E{n}]" for n in out)

    return re.sub(r"\[E\d+(?:\s*[,;\u2013-]\s*E?\d+)+\]", each, text)


def verify(g: RepoGraph, text: str, cites: list[dict]) -> tuple[str, list[dict], int]:
    """Remove markers without evidence and flag file names that are not in the repository."""
    known = {c["id"] for c in cites}
    removed = 0

    def marker(m: re.Match) -> str:
        nonlocal removed
        if m[1] in known:
            return m[0]
        removed += 1
        return ""

    text = re.sub(r"\[(E\d+)\]", marker, _markers(text))
    for name in set(re.findall(r"`([\w\-./]+/[\w\-.]+\.\w{1,5})`", text)):
        if not g.search_files(name, 1):
            removed += 1
            text = text.replace(f"`{name}`", f"`{name}` (not found in this repository)")
    used = {m for m in re.findall(r"\[(E\d+)\]", text)}
    return text, [c for c in cites if c["id"] in used], removed

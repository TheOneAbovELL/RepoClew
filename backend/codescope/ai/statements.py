"""The statements of one function as short sentences that follow its structure: what it checks, and what it then does."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..intel.naming import clause

_QUIET = re.compile(r"^(?:Define `(?!\w+` taking)|Docstring|Import|Make `|Nothing|Empty|Closing|End of)")


@dataclass
class Statement:
    start: int
    text: str
    note: str = ""  # the author's comment directly above it
    inside: list[Statement] = field(default_factory=list)


def first_sentence(t: str) -> str:
    """Up to the first full stop outside of code. What follows teaches programming, not this function."""
    for m in re.finditer(r"[.]\s+(?=[A-Z])", t):
        if t.count("`", 0, m.start()) % 2 == 0 and t.count("“", 0, m.start()) == t.count("”", 0, m.start()):
            return t[: m.start()]
    return t.rstrip(". ")


def tree(lines: list[dict]) -> list[Statement]:
    """Explained lines, nested by their depth. The definition itself, its documentation and imports are left out."""
    top: list[Statement] = []
    stack: list[tuple[int, Statement]] = []
    note = ""
    for x in lines:
        t = x["text"]
        if x["depth"] == 0:
            continue
        if t.startswith("Comment:"):
            said = re.search(r"“(.+)”", t)
            note = said[1] if said else ""
            continue
        if _QUIET.match(t):
            note = ""
            continue
        while stack and stack[-1][0] >= x["depth"]:
            stack.pop()
        s = Statement(x["start"], t, note)
        note = ""
        (stack[-1][1].inside if stack else top).append(s)
        stack.append((x["depth"], s))
    return top


_FORMS = (
    (r"Bind (`[^`]+`) to (.+)", r"sets \1 to \2"), (r"Initialise (`[^`]+`) to (.+)", r"starts with \1 as \2"), (r"Set instance field (`[^`]+`) to (.+)", r"stores \2 in its field \1"), (r"Set (.+?) to (.+)", r"sets \1 to \2"),
    (r"Call (.+)", r"calls \1"), (r"Return(?: early)?$", "returns"), (r"Return (.+)", r"returns \1"), (r"Raise (.+?)(?:, unwinding to the nearest matching handler)?", r"raises \1"), (r"Destructure (.+) into (.+)", r"splits \1 into \2"), (r"Scoped resource (`[^`]+`).*", r"works with \1 and closes it afterwards"),
    (r"Counted loop: init `[^`]*`, condition (`[^`]+`).*", r"repeats while \1"), (r"Evaluates to (.+), the function's result", r"returns \1"), (r"(`[^`]+`)( \(stopping here if it failed\))", r"calls \1\2"), (r"Define (`[^`]+`).*", r"defines \1"), (r"Declares (.+)", r"declares \1"),
)


def _act(t: str) -> str:
    for p, r in _FORMS:
        if m := re.fullmatch(p, t, re.S):
            return m.expand(r)
    return clause(t) or t[:1].lower() + t[1:]


def _condition(t: str) -> str:
    m = re.match(r"(?:Else, b|B)ranch on (`[^`]+`)", t)
    return re.sub(r"^`\((.*)\)`$", lambda x: f"`{x[1]}`" if x[1].count("(") == x[1].count(")") and ")" not in x[1].split("(")[0] else x[0], m[1]) if m else t


def tell(s: Statement, budget: int = 3) -> str:
    """One statement with what depends on it, without a subject: "if `rv is None`, raises …"."""
    t = first_sentence(s.text)
    before = ""
    if m := re.match(r"(.+?); then (branch on .+)", t, re.S):
        before, t = _act(m[1]) + "; ", m[2][:1].upper() + m[2][1:]
    then = [x for x in s.inside if not re.match(r"Else|Fallback|Handle|Always|Finally|Otherwise", x.text)]
    other = [x for x in s.inside if x not in then]
    acts = [tell(x, 1) for x in then[:budget]]
    more = len(then) - len(acts)
    body = " and ".join([", ".join(acts[:-1]), acts[-1]]) if len(acts) > 1 else acts[0] if acts else ""
    if more > 0:
        body += f", and {more} more step{'s' if more > 1 else ''}"
    rest = "".join(f"; {tell(x, 1)}" for x in other[:3] if budget > 1)
    if re.match(r"Branch on", t):
        return f"{before}if {_condition(t)}{', ' + body if body else ''}{rest}"
    if re.match(r"Else, branch on", t):
        return f"otherwise, if {_condition(t)}{', ' + body if body else ''}{''.join(f'; {tell(x, 1)}' for x in other[:2])}"
    if t.startswith("Fallback branch"):
        return f"otherwise {body or 'goes on'}"
    if m := re.match(r"Iterate over (.+), binding each element to (.+)", t, re.S):
        return f"for each {m[2]} of {m[1]}{', ' + body if body else ''}{rest}"
    if t.startswith("Guarded block"):
        return f"tries this: {body}{rest}" if body else f"tries the next steps{rest}"
    if m := re.match(r"Handle (.+)", t):
        what = "that fails" if m[1].startswith("every") else f"{m[1]} occurs"
        return f"if {what}, {body or 'goes on'}"
    return f"{before}{_act(t)}{': ' + body if body else ''}{rest}"


def sentences(lines: list[dict], most: int = 7) -> list[tuple[str, int]]:
    """(sentence, line) for the main statements of a function, in order."""
    top = tree(lines)
    out = []
    for s in top[: most if len(top) <= most else most - 1]:
        t = tell(s)
        t = t if len(t) < 330 else t[:325].rsplit(" ", 1)[0] + " …"
        t = t + ("`" if t.count("`") % 2 else "")
        said = f" The author notes: “{s.note[:160]}”" if s.note and len(s.note) > 12 else ""
        out.append((f"{t[:1].upper()}{t[1:]}.{said}", s.start))
    return out


__all__ = ["Statement", "first_sentence", "sentences", "tell", "tree"]

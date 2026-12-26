"""Measure stories without a model: uv run python -m evaluation.story_quality DATA_FOLDER [--verbose] [--save FILE]

Reads the repositories that were imported into DATA_FOLDER, a throwaway folder such as the one that scripts/benchmark.py
keeps with KEEP. It tells about seven subjects of each at every level: the repository, its largest folder with code, its two
most connected files, its most used type, and functions from its main flows. For each story it checks that every place and
every name in it exists, that no point repeats another, how hard the texts for beginners are to read, how much the levels
have in common, and whether each of the five questions has an answer.
"""

from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
from collections import Counter
from functools import cache
from itertools import combinations
from pathlib import Path

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")
EACH = 7
KEYS = ("what", "why", "how", "where", "whatif")


def trigrams(text: str) -> set[tuple[str, ...]]:
    """Three words in a row. Code and quotations count as one word that is always the same, because names have to be the same at every level."""
    w = re.findall(r"[a-z]+|\x01", re.sub(r"`[^`]*`|“[^”]*”", " \x01 ", text).lower())
    return {t for t in zip(w, w[1:], w[2:], strict=False) if t.count("\x01") < 2}


def overlap(a: str, b: str) -> float:
    """The part of the shorter text that stands in the other one as well."""
    x, y = trigrams(a), trigrams(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def points(o: dict) -> list[dict]:
    return [p for s in o["sections"] for p in s["points"]]


def told(o: dict) -> str:
    return "\n".join([o["short"], *(p["text"] for p in points(o)), *(s["text"] for s in o["steps"])])


def sentence_lengths(o: dict) -> list[int]:
    bare = re.sub(r"`[^`]*`", "code", told(o))
    return [n for line in bare.split("\n") for x in re.split(r"(?<=[.?!])\s+(?=[A-Z“])", line) if (n := len(re.findall(r"[\w'’-]+", x)))]


def unexplained(o: dict) -> tuple[int, int]:
    """(words of the trade that are used and not explained, all words)."""
    from codescope.intel import glossary

    known = {glossary.base(t["term"]) or t["term"].lower() for t in o["terms"]}
    text = re.sub(r"`[^`]*`", " ", told(o))
    return sum(b not in known for w in re.findall(r"[A-Za-z]+", text) if (b := glossary.base(w))), len(re.findall(r"[\w'’-]+", text))


def subjects(g) -> list[tuple[str, dict]]:  # noqa: ANN001
    from sqlalchemy import func, select

    from codescope.intel.model import FUNCTION_KINDS, TYPE_KINDS
    from codescope.models import File, Relationship, Symbol
    from codescope.services import flows

    folders = sorted((m for m in g.v.overview["modules"] if m["path"] and m["layer"] not in ("Tests", "Infrastructure")), key=lambda m: -m["lines"])
    out: list[tuple[str, dict]] = [("the repository", {}), *((m["path"], {"path": m["path"]}) for m in folders[:1])]
    files = g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(False), File.parsed.is_(True), File.lines > 20).order_by(File.importance.desc(), File.path).limit(2))
    out += [(p, {"path": p}) for p in files]
    used = select(Relationship.dst_symbol_id, func.count().label("n")).where(Relationship.version_id == g.v.id).group_by(Relationship.dst_symbol_id).subquery()
    q = select(Symbol.id, Symbol.name).join(used, used.c.dst_symbol_id == Symbol.id).join(File, File.id == Symbol.file_id).where(Symbol.kind.in_(TYPE_KINDS), File.is_test.is_(False)).order_by(used.c.n.desc(), Symbol.id).limit(1)
    out += [(name, {"symbol_id": i}) for i, name in g.db.execute(q)]
    chosen: list[int] = []
    for f in flows.catalogue(g).flows:  # where a flow starts, and the first function that it leads to
        for i in (f.start.root, f.steps[0].to if f.steps else 0):
            if i > 0 and i not in chosen and g.symbol(i).kind in FUNCTION_KINDS:
                chosen.append(i)
    return out + [(g.symbol(i).name, {"symbol_id": i}) for i in chosen[: EACH - len(out)]]


class Checker:
    """Whether the places and names of a story exist in the repository."""

    def __init__(self, g):  # noqa: ANN001
        from sqlalchemy import select

        from codescope.models import Endpoint, File, Symbol

        self.lines = dict(g.db.execute(select(File.path, File.lines).where(File.version_id == g.v.id)).all())
        self.names = set(g.db.scalars(select(Symbol.name).where(Symbol.version_id == g.v.id))) | {"(top level)"}
        self.paths = {"/".join(p.split("/")[:i]) for p in self.lines for i in range(1, p.count("/") + 2)}
        for p in self.paths:
            self.names |= {p, p.rsplit("/", 1)[-1]}
        for method, p in g.db.execute(select(Endpoint.method, Endpoint.path).where(Endpoint.version_id == g.v.id)):
            self.names |= {p, f"{method} {p}"}
        self.anywhere = cache(lambda text: bool(g.search_text(text, limit=1)["files"]))  # an author may name something that stands elsewhere
        self.source = cache(lambda path: self.flat(g.source(g.file(path)).decode("utf-8", "replace")))

    @staticmethod
    def flat(text: str) -> str:
        return re.sub(r"\s+", "", text).replace("`", "'")

    def place(self, path: str, line: int) -> bool:
        return not path or path in self.paths and 1 <= line <= max(1, self.lines.get(path, 1))

    def name(self, said: str, near: set[str]) -> bool:
        """A symbol, a path or an address, or text that stands in one of the files of the story. A cut text counts by its beginning, a negated condition by its inside."""
        inner = re.sub(r"^not \((.*)\)$|^not (.*)$", lambda m: m[1] or m[2], said).rstrip("…")
        pieces = [x for x in re.split(r"\(…\)", self.flat(inner)) if x]
        sources = [self.source(p) for p in near if p in self.lines]
        return said in self.names or any(all(x in s for x in pieces) for s in sources) or bool(m := re.fullmatch(r"(\S+) in (\S+)", said)) and m[1] in self.names and m[2] in self.names or self.anywhere(inner)

    def wrong(self, o: dict) -> list[str]:
        rows = [*points(o), *o["steps"]]
        out = [f"no place {x['path']}:{x['line']}" for x in rows if not self.place(x["path"], x["line"])]
        out += [f"no path {x['path']}" for x in o["next"] + o["questions"] if x["path"] and x["path"] not in self.paths]
        near = {o["subject"]["path"], *(x["path"] for x in rows)}
        texts = [o["short"], *(x["text"] for x in rows), *(q["text"] for q in o["questions"])]
        return list(dict.fromkeys(out + [f"no name {x}" for t in texts for x in re.findall(r"`([^`]+)`", t) if not self.name(x, near)]))


def measure(verbose: bool = False) -> dict:
    from sqlalchemy import select

    from codescope.db import session_scope
    from codescope.models import Repository
    from codescope.services import story
    from codescope.services.graph import RepoGraph
    from codescope.services.story_text import same

    begun = time.perf_counter()
    wrong: list[str] = []
    repeats: list[str] = []
    lengths: list[int] = []
    pairs: dict[tuple[str, str], list[float]] = {p: [] for p in combinations(LEVELS, 2)}
    answered: Counter = Counter()
    hard = words = unknown = asked = names = count = 0
    first, later = [], []
    done: set[str] = set()
    with session_scope() as db:
        for repo in db.scalars(select(Repository).where(Repository.current_version_id.is_not(None)).order_by(Repository.name, Repository.created_at.desc())).all():
            if repo.name in done:
                continue
            done.add(repo.name)
            g = RepoGraph.current(db, repo)
            check = Checker(g)
            for title, key in subjects(g):
                stories = {}
                for level in LEVELS:
                    t = time.perf_counter()
                    o = stories[level] = story.tell(g, level, **key)
                    (first if level == LEVELS[0] else later).append(time.perf_counter() - t)
                    who = f"{repo.name}, {title}, {level}"
                    wrong += [f"{who}: {x}" for x in check.wrong(o)]
                    names += len(re.findall(r"`[^`]+`", told(o))) + len(points(o)) + len(o["steps"])
                    repeats += [f"{who}: {a} / {b}" for a, b in combinations([o["short"], *(p["text"] for p in points(o))], 2) if same(a, b)]
                    answered.update(s["key"] for s in o["sections"])
                    unknown += len(o["unknown"])
                    asked += 4 <= len(o["questions"]) <= 7
                count += 1
                lengths += sentence_lengths(stories["beginner"])
                a, b = unexplained(stories["beginner"])
                hard, words = hard + a, words + b
                for p in pairs:
                    pairs[p].append(overlap(told(stories[p[0]]), told(stories[p[1]])))
    if verbose:
        print("\n".join([*wrong[:60], "", *repeats[:30], ""]))
    total = count * len(LEVELS)
    means = {p: statistics.mean(v) for p, v in pairs.items()}
    near = max(means, key=lambda p: means[p])
    part = lambda n, of: round(100 * n / of, 1)  # noqa: E731
    return {"Repositories and subjects": f"{len(done)} and {count}", "Places and names checked": names, "Places and names that do not exist": len(wrong), "Points that repeat another one": len(repeats),
            "Words in a sentence (beginner)": round(statistics.mean(lengths), 1), "Sentences of more than 25 words, % (beginner)": part(sum(n > 25 for n in lengths), len(lengths)), "Words of the trade without an explanation, % (beginner)": part(hard, words),
            "Text shared by two levels, %": part(statistics.mean(means.values()), 1), f"The closest levels ({near[0]}, {near[1]}), %": part(means[near], 1),
            **{f"Stories that answer “{k}”, %": part(answered[k], total) for k in KEYS}, "Things said to be unknown, per story": round(unknown / total, 2), "Stories with four to seven questions, %": part(asked, total),
            "Seconds for the first level (median, most)": f"{statistics.median(first):.2f}, {max(first):.2f}", "Seconds for another level (median)": round(statistics.median(later), 3), "Seconds in all": round(time.perf_counter() - begun, 1)}


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "").resolve()
    if not list(folder.glob("*.db")):
        sys.exit("There is no database in that folder. Import repositories into it first, for example with KEEP and scripts/benchmark.py.")
    os.environ.update({"CODESCOPE_ENV": "test", "CODESCOPE_DATA_DIR": str(folder), "CODESCOPE_SECRET_KEY": "benchmark-key-benchmark-key-benchmark"})
    result = measure("--verbose" in sys.argv)
    for k, v in result.items():
        print(f"{k:<62} {v}")
    if "--save" in sys.argv:
        Path(sys.argv[sys.argv.index("--save") + 1]).write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()

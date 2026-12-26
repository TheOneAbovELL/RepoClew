"""Make ``codescope/intel/library_models.json.gz`` from the library models of CodeQL. Run by hand; only the result is part of the product.

    uv run python scripts/build_library_models.py path/to/codeql-main.zip

The archive is only read. The models are data under the MIT licence, see ``THIRD_PARTY_NOTICES.md``. What is taken
over is a selection in another form:

- Rows that people wrote, for Java, Go, C#, Swift, C, C++ and Rust. Generated and experimental rows are left out.
- Kinds that say where a value goes to or comes from. Rules about cryptography, passwords, patterns and prompts are left out.
- Overloads are merged. An argument that matters in some of them only is marked with ``?``: ``2!database?``.
- Steps through a field, an element or a function that is handed over are left out, and ``+`` says that there were some.
- What is written into a file is ``written``, to keep it apart from the choice of the file.

An entry is a text of marks: ``0!database`` (argument 0 ends up in a database), ``=!database`` (so does what is written
to this field), ``<request`` (the result comes from a request), ``.<request`` (so does this field), ``0>`` (the result is
made from argument 0), ``0>this`` (the object is changed with it). An argument is a number, a name or ``this``.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "codescope" / "intel" / "library_models.json.gz"
LANGUAGES = {"java": "java", "go": "go", "csharp": "csharp", "unified": "swift", "cpp": "cpp", "rust": "rust"}
SINKS = {"sql-injection": "database", "nosql-injection": "database", "database-store": "database", "command-injection": "process", "code-injection": "process", "groovy-injection": "process", "ognl-injection": "process", "jexl-injection": "process",
         "mvel-injection": "process", "template-injection": "process", "js-injection": "page", "html-injection": "page", "path-injection": "file", "file-content-store": "written", "request-forgery": "network", "request-url": "network", "remote-sink": "network",
         "url-redirection": "response", "url-forward": "response", "response-splitting": "response", "log-injection": "output"}
SOURCES = {"remote": "request", "environment": "environment", "file": "file", "stdin": "input", "commandargs": "input", "database": "database"}
CLIENT = re.compile(r"client|socket|^java\.net|rabbitmq|jms|kafka|apache\.http|okhttp|retrofit|^hyper|reqwest|Response|curl|^$", re.I)  # "remote" is an answer here, not a request
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.S)


def rows_of(name: str, raw: str) -> list[tuple[str, list]]:
    """(table, row) for each row of a model file."""
    if name.endswith(".json"):
        raw = _TOKEN.sub(lambda m: m[0] if m[0][0] == '"' else "", raw)
        raw = re.sub(r",(\s*[\]}])", r"\1", re.sub(r"\](\s*\n\s*)\[", r"],\1[", raw))
        return [(x["addsTo"]["extensible"], r) for x in json.loads(raw).get("extensions") or [] for r in x["data"] or []]
    out, table = [], ""
    for line in raw.splitlines():
        if m := re.match(r"\s*extensible:\s*(\w+)", line):
            table = m[1]
        elif m := re.match(r"\s*- (\[.*\])\s*(#.*)?$", line):
            out.append((table, json.loads(re.sub(r"\bTrue\b", "true", re.sub(r"\bFalse\b", "false", m[1])))))
    return out


def places(access: str) -> list[str]:
    """``Argument[0..1].Element`` -> 0, 1. An empty list for anything that is not an argument."""
    m = re.match(r"Argument\[([^\]]*)\]", access)
    if not m or ".Parameter[" in access:
        return []
    out = []
    for part in m[1].split(","):
        part = part.strip().lstrip("*@")
        if r := re.fullmatch(r"(\d+)\.\.(\d+)", part):
            out += [str(i) for i in range(int(r[1]), int(r[2]) + 1)][:12]
        elif part in ("this", "self", "-1"):
            out.append("this")
        elif re.fullmatch(r"\d+|\w+:?", part):
            out.append(part.rstrip(":"))
    return out


def owner_and_name(lang: str, r: list) -> list[tuple[str, str]]:
    """Where a row belongs: (type or package, method). Rust gives the public path of a crate too."""
    if lang == "rust":
        if m := re.match(r"<(.+?)(?: as (.+?))?>::(\w+)$", r[0]):
            owners, name = [x for x in (m[1], m[2]) if x and re.fullmatch(r"[\w:]+", x)], m[3]
        else:
            path, _, name = r[0].rpartition("::")
            owners = [path]
        out = []
        for o in owners:
            parts = o.split("::")
            crate = {"alloc": "std", "core": "std", "sqlx_core": "sqlx", "mysql_common": "mysql"}.get(parts[0], parts[0])
            rest = parts[1:]
            if rest and rest[-1] == name:  # sqlx_core::query::query is reached as sqlx::query
                rest = rest[:-1]
            out.append(("::".join([crate, *rest]), name))
            if rest and rest[-1][:1].isupper() and len(rest) > 1 and crate not in ("std", "tokio", "async_std"):
                out.append((f"{crate}::{'blocking::' if 'blocking' in rest else ''}{rest[-1]}", name))
            elif rest and crate == "sqlx" and len(rest) == 1 and rest[0].startswith(name.split("_")[0]):
                out.append((crate, name))
        return list(dict.fromkeys(out))
    package, typ, name = r[0], re.sub(r"<.*>", "", r[1]).replace("$", "."), re.sub(r"<.*>|\(.*\)", "", r[3])
    return [(".".join(x for x in (package, typ) if x), name or typ.rsplit(".", 1)[-1])]


def build(archive: Path) -> dict:
    found: dict[str, dict] = {x: defaultdict(lambda: defaultdict(lambda: defaultdict(set))) for x in LANGUAGES.values()}
    groups: dict[str, list[str]] = defaultdict(list)
    kept: list[tuple[str, str, list]] = []
    with zipfile.ZipFile(archive) as z:
        commit = z.comment.decode("ascii", "replace")
        for i in z.infolist():
            path = i.filename.split("/", 1)[-1]
            top = path.split("/")[0]
            if top not in LANGUAGES or "/ql/lib/" not in path or "/generated/" in path or not re.search(r"(^|[./])model\.(json|yml)$", path):
                continue
            for table, r in rows_of(path, z.read(i).decode("utf-8")):
                if table == "packageGrouping":
                    groups["group:" + r[0]].append(r[1].removeprefix("fixed-version:"))
                elif re.fullmatch(r"(legacy)?(source|sink|summary)Model", table, re.I) and not str(r[-1]).endswith("generated"):
                    kept.append((LANGUAGES[top], table.lower().removeprefix("legacy")[:-5], r))
    used: Counter = Counter()
    for lang, table, r in kept:
        signature = "" if lang == "rust" else r[4]
        if table == "summary":
            source, target, kind = r[-4], r[-3], r[-2]
            goes = re.fullmatch(r"ReturnValue(\[\*?0?\])?|Argument\[(this|self|-1)\]", target)
            if goes and re.fullmatch(r"Argument\[[^\]]*\](\.(Element|ArrayElement|Reference))?", source):
                marks = [f"{a}{'=' if kind == 'value' else '>'}{'this' if goes[2] else ''}" for a in places(source)]
            else:
                marks = ["+"]
        else:
            access, kind = r[-3], r[-2].split("[")[0]
            known = (SINKS if table == "sink" else SOURCES).get(kind)
            if not known:
                continue
            if table == "sink":
                marks = [f"{a}!{known}" for a in places(access)] or ([f"=!{known}"] if access == "" else [])
            else:
                if kind == "remote" and CLIENT.search(r[0] if lang == "rust" else f"{r[0]}.{r[1]}"):
                    known = "network"
                made = r[1] == r[3] and access == "Argument[this]" if lang != "rust" else False
                marks = [f"<{known}"] if access.startswith("ReturnValue") or made else [f".<{known}"] if access == "" else []
        for owner, name in owner_and_name(lang, r) if marks else []:
            package = owner.split(".", 1)[0] if owner.startswith("group:") else ""
            for full in [x + owner[len(package):] for x in groups[package]] if package else [owner]:
                if name.startswith(("get_", "set_")) and lang == "csharp":
                    if name[0] == "g" and marks[0][0] == "<":
                        found[lang][full][name[4:]]["."] |= {"." + m for m in marks}
                    elif name[0] == "s" and "!" in marks[0]:
                        found[lang][full][name[4:]]["."] |= {"=" + m[m.index("!"):] for m in marks}
                    continue
                if name == full.rsplit(".", 1)[-1].rsplit("::", 1)[-1] and lang in ("java", "csharp"):  # a constructor gives back the object that it fills
                    marks = [m.removesuffix("this") for m in marks]
                found[lang][full][name][signature] |= set(marks)
                used[lang, table] += 1
    out: dict = {"notice": "Made from the library models of CodeQL, Copyright (c) 2006-2025 GitHub, Inc., MIT License. Selected and converted. The licence text is in THIRD_PARTY_NOTICES.md.", "source": "https://github.com/github/codeql", "commit": commit}
    for lang, owners in found.items():
        table_ = out[lang] = {}
        for owner, names in sorted(owners.items()):
            for name, forms in sorted(names.items()):
                sinks = {frozenset(m for m in marks if "!" in m) for marks in forms.values()} - {frozenset()}
                every = set().union(*forms.values())
                if every != {"+"}:
                    table_.setdefault(owner, {})[name] = " ".join(m + "?" if "!" in m and any(m not in s for s in sinks) else m for m in sorted(every))
    print({f"{a} {b}": n for (a, b), n in sorted(used.items())})
    return out


def main() -> None:
    data = json.dumps(build(Path(sys.argv[1])), separators=(",", ":"), sort_keys=False).encode()
    OUT.write_bytes(gzip.compress(data, 9, mtime=0))
    print(f"{OUT.name}: {OUT.stat().st_size:,} bytes, {len(data):,} unpacked")


if __name__ == "__main__":
    main()

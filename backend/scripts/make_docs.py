"""Rebuild the generated parts of docs/ from the code: uv run python scripts/make_docs.py [--check]"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("REPOCLEW_ENV", "test")
DOCS = Path(__file__).resolve().parents[2] / "docs"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def database() -> str:
    from repoclew.models import Base

    out = ["```mermaid", "erDiagram"]
    for t in Base.metadata.tables.values():
        out.append(f"  {t.name} {{")
        for c in t.columns:
            kind = re.sub(r"\(.*", "", str(c.type)).lower().replace(" ", "_")
            key = "PK" if c.primary_key else "FK" if c.foreign_keys else "UK" if c.unique else ""
            out.append(f"    {kind} {c.name} {key}".rstrip())
        out.append("  }")
    for t in Base.metadata.tables.values():
        for c in t.columns:
            for fk in c.foreign_keys:
                out.append(f"  {fk.column.table.name} {'|o' if c.nullable else '||'}--o{{ {t.name} : {c.name}")
    return "\n".join([*out, "```"])


def languages() -> str:
    from repoclew.intel.languages import CAPABILITIES, LANGUAGES

    mark = {"full": "Full", "partial": "Partial", "none": "–", "na": "n/a"}
    rows = [f"| Language | {' | '.join(CAPABILITIES)} |", "| --- |" + " --- |" * len(CAPABILITIES)]
    for x in sorted(LANGUAGES, key=lambda x: (x.group, x.name)):
        rows.append(f"| {x.name} | " + " | ".join(mark.get(x.capabilities[c], str(x.capabilities[c])) for c in CAPABILITIES) + " |")
    return "\n".join(rows)


def frameworks() -> str:
    from evaluation.framework_table import BUILT_FIRST, FIRST, ROWS
    from evaluation.frameworks import HERE, read

    projects = {f.stem: read(f.stem) for f in sorted(HERE.glob("*.txt"))}
    out: list[str] = []
    area = ""
    for group, name, state, used, _test, what, missing in ROWS:
        if group != area:
            area = group
            out += ["", f"### {group}", "", "| | State | What is read | What is not | Checked on |", "| --- | --- | --- | --- | --- |"]
        out.append(f"| {name} | {state[:1].upper() + state[1:]} | {what} | {missing} | {', '.join(f'[{p}](#{p})' for p in used.split()) or '–'} |")
    out += ["", "### The projects", "", "| Project | Commit | Covers | Statements | Held in the first run |", "| --- | --- | --- | --- | --- |"]
    for stem, (head, lines) in projects.items():
        repo, sha = head["project"].split("@")
        first = "built first" if stem in BUILT_FIRST else f"{FIRST[stem][0]} of {FIRST[stem][1]}"
        out.append(f"| <a id=\"{stem}\"></a>{stem} | [{repo}](https://github.com/{repo}/tree/{sha}/{head.get('folder', '')}) | {head['covers']} | {len(lines)} | {first} |")
    a, b = (sum(x[i] for x in FIRST.values()) for i in (0, 1))
    out += ["", f"{len(projects)} projects with {sum(len(x[1]) for x in projects.values())} statements. In the first run {a} of {b} held in the {len(FIRST)} projects that were not used for building."]
    return "\n".join(out)


def api() -> str:
    from repoclew.main import create_app

    spec = create_app().openapi()
    schemas = spec.get("components", {}).get("schemas", {})

    def kind(s: dict) -> str:
        if "$ref" in s:
            return s["$ref"].rsplit("/", 1)[-1]
        if "anyOf" in s:
            return " or ".join(kind(x) for x in s["anyOf"])
        if "enum" in s or "const" in s:
            return " \\| ".join(f"`{v}`" for v in s.get("enum", [s.get("const")]))
        return f"list of {kind(s.get('items', {}))}" if s.get("type") == "array" else s.get("type", "any")

    out: list[str] = []
    section = ""
    for path, ops in sorted(spec["paths"].items()):
        head = path.split("/")[2] if path.startswith("/api/") and len(path.split("/")) > 2 else "service"
        if head != section:
            section = head
            out += [f"### {section}", "", "| Method | Path | Purpose | Input |", "| --- | --- | --- | --- |"]
        for method, op in ops.items():
            params = [f"`{p['name']}`{'' if p.get('required') else '?'}" for p in op.get("parameters", []) if p["in"] == "query"]
            for media in op.get("requestBody", {}).get("content", {}).values():
                ref = kind(media["schema"])
                params += [f"`{n}`{'' if n in schemas.get(ref, {}).get('required', []) else '?'}: {kind(s)}" for n, s in schemas.get(ref, {}).get("properties", {}).items()]
            text = (op.get("description") or op["summary"]).split("\n")[0].replace("|", "\\|")
            out.append(f"| {method.upper()} | `{path}` | {text} | {', '.join(params) or '–'} |")
    text = "\n".join(out)
    return re.sub(r"\n(### )", r"\n\n\1", text).strip()


def main() -> int:
    stale = []
    for name, body in {"DATABASE_DESIGN.md": database(), "SUPPORTED_LANGUAGES.md": languages(), "SUPPORTED_FRAMEWORKS.md": frameworks(), "API_SPECIFICATION.md": api()}.items():
        p = DOCS / name
        old = p.read_text(encoding="utf8")
        new = re.sub(r"(<!-- generated -->\n).*?(<!-- /generated -->)", lambda m, b=body: m[1] + b + "\n" + m[2], old, flags=re.S)
        if new != old:
            stale.append(name)
            if "--check" not in sys.argv:
                p.write_text(new, encoding="utf8", newline="\n")
    print("Out of date: " + ", ".join(stale) if stale else "Documentation is current.")
    return 1 if stale and "--check" in sys.argv else 0


if __name__ == "__main__":
    raise SystemExit(main())

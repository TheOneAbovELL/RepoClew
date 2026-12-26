"""References inside languages that describe instead of run: Terraform, GraphQL, Protocol Buffers, Docker, YAML, JSON, XML, CSS, SQL, Markdown.

``finish`` looks at one file while it is parsed. It adds the symbols that others point to and notes every place that
points somewhere in one entry of ``ParsedFile.wires``: ``{"kind": "mentions", "line": 1, "rows": [[sort, name, line, owner, target]]}``.
``owner`` is the symbol around the place and ``target`` the symbol that is meant, each as an index or -1. A place whose
target is settled by the file itself has one; the others wait for ``link_config``, which knows all files.

``link_config`` works on the whole repository in every run, so an update gives the same as a fresh import.
A name that several unrelated definitions share is left alone.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

from .model import Edge, ParsedFile, Symbol

if TYPE_CHECKING:
    from .linking import Linker, SymRef

MAX_ROWS = 4000    # places noted in one file
MAX_ADDED = 2000   # symbols added to one file
MAX_WALK = 400_000
MAX_NAME = 200
_JSX = {"jsx", "tsx", "javascript"}
_STYLES = {"css", "scss"}


def text_of(n) -> str:  # noqa: ANN001
    return n.text.decode("utf-8", "replace") if n is not None and n.text else ""


def line_of(n) -> int:  # noqa: ANN001
    return n.start_point[0] + 1


def walk(root, limit: int = MAX_WALK) -> Iterator:  # noqa: ANN001
    """Named nodes in the order of the source."""
    stack = [root]
    while stack and (limit := limit - 1) > 0:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.named_children))


def child(n, *types: str):  # noqa: ANN001, ANN202
    return next((c for c in n.named_children if c.type in types), None)


class Notes:
    """What one file gives and mentions."""

    def __init__(self, out: ParsedFile, src: bytes, root: object = None):
        self.out, self.src, self.root = out, src, root
        self.rows: list[list] = []
        self.more: dict[str, object] = {}
        self.added = 0

    def say(self, sort: str, name: str, line: int, target: int = -1, owner: int | None = None) -> None:
        if name and len(name) <= MAX_NAME and len(self.rows) < MAX_ROWS:
            self.rows.append([sort, name, line, -2 if owner is None else owner, target])

    def add(self, name: str, kind: str, first: int, last: int, signature: str, parent: int | None = None, name_line: int = 0) -> int:
        if self.added >= MAX_ADDED or not name:
            return -1
        self.added += 1
        self.out.symbols.append(Symbol(name[:120], kind, first, max(first, last), signature=re.sub(r"\s+", " ", signature[:400]).strip()[:120], parent=parent, name_line=name_line or first))
        return len(self.out.symbols) - 1

    def at(self, n, name: str, kind: str, parent: int | None = None) -> int:  # noqa: ANN001
        last = n.end_point[0] + (0 if n.end_point[1] == 0 and n.end_point[0] > n.start_point[0] else 1)
        first_line = self.src[n.start_byte: n.start_byte + 400].decode("utf-8", "replace").split("\n", 1)[0]
        return self.add(name, kind, line_of(n), last, first_line, parent)

    def close(self) -> None:
        if not self.rows and not self.more:
            return
        _owners(self.out.symbols, self.rows)
        self.out.wires.append({"kind": "mentions", "line": 1, "rows": self.rows} | self.more)


def _owners(symbols: list[Symbol], rows: list[list]) -> None:
    """Fill in the innermost symbol around each place. Two symbols on the same single line cannot be told apart, so neither is taken."""
    order = sorted(range(len(symbols)), key=lambda i: (symbols[i].start_line, -symbols[i].end_line, i))
    at, stack = 0, []
    for row in sorted(rows, key=lambda r: r[2]):
        while at < len(order) and symbols[order[at]].start_line <= row[2]:
            stack.append(order[at])
            at += 1
        while stack and symbols[stack[-1]].end_line < row[2]:
            stack.pop()
        if row[3] != -2:
            continue
        found = next((i for i in reversed(stack[-60:]) if symbols[i].end_line >= row[2]), -1)
        if found >= 0 and len(stack) > 1:
            a, b = symbols[found], symbols[stack[-2]]
            if stack[-1] == found and a.start_line == a.end_line == b.start_line == b.end_line and a.parent == b.parent and a.parent != stack[-2]:
                found = a.parent if a.parent is not None else -1
        row[3] = found


# ---- one file: Terraform and HCL --------------------------------------------------------------------
_META = {"source", "version", "providers", "count", "for_each", "depends_on", "lifecycle"}


def _hcl(k: Notes) -> None:
    symbols = k.out.symbols
    blocks = {(s.start_line, s.name): i for i, s in enumerate(symbols) if s.kind == "block"}
    body = child(k.root, "body") or k.root
    for n in body.named_children:
        if n.type == "attribute":  # terraform.tfvars
            k.say("tf-value", text_of(child(n, "identifier")), line_of(n), owner=-1)
        elif n.type == "block":
            kind, *labels = [text_of(c).strip('"') for c in n.named_children if c.type in ("identifier", "string_lit")] or [""]
            idx = blocks.get((line_of(n), ".".join([kind, *labels])))
            inside = child(n, "body")
            attributes = [a for a in inside.named_children if a.type == "attribute"] if inside is not None else []
            if kind == "locals":
                for a in attributes:
                    k.at(a, f"local.{text_of(child(a, 'identifier'))}", "variable", idx)
            elif kind == "module" and labels:
                for a in attributes:
                    name = text_of(child(a, "identifier"))
                    if name == "source" and (m := re.fullmatch(r"\"(\.{1,2}(?:/[^\"$%]*)?)\"", text_of(child(a, "expression")).strip())):
                        k.say("tf-source", f"{labels[0]} {m[1]}", line_of(a))
                    elif name not in _META:
                        k.say("tf-argument", f"{labels[0]} {name}", line_of(a))
            if kind == "variable" and labels and idx is not None:
                symbols[idx].name = f"var.{labels[0]}"[:120]  # as it is written where it is used
    for n in walk(body):
        if n.type != "variable_expr" or n.parent is None:
            continue
        parts, following = [text_of(n)], False
        for c in n.parent.named_children:
            if following:
                if c.type == "get_attr":
                    parts.append(text_of(child(c, "identifier")))
                elif c.type not in ("index", "splat", "comment"):
                    break
            following = following or c == n
        if len(parts) < 2:
            continue
        head = parts[0]
        if head in ("var", "local"):
            k.say("tf", f"{head}.{parts[1]}", line_of(n))
        elif head == "module":
            k.say("tf", f"module.{parts[1]}", line_of(n))
            if len(parts) > 2:
                k.say("tf-output", f"{parts[1]} {parts[2]}", line_of(n))
        elif head == "data" and len(parts) > 2:
            k.say("tf", ".".join(parts[:3]), line_of(n))
        elif head not in ("each", "self", "count", "path", "terraform", "dependency", "include"):
            k.say("tf", f"resource.{head}.{parts[1]}", line_of(n))


# ---- one file: GraphQL and Protocol Buffers -----------------------------------------------------------
_GQL_PLAIN = {"String", "Int", "Float", "Boolean", "ID"}


def _graphql(k: Notes) -> None:
    for n in walk(k.root):
        if n.type == "fragment_definition":
            k.at(n, text_of(child(n, "fragment_name")), "fragment")
        elif n.type == "operation_definition" and (name := child(n, "name")) is not None:
            k.at(n, text_of(name), "operation")
        elif n.type == "named_type" and (name := text_of(n)) not in _GQL_PLAIN:
            p = n.parent
            while p is not None and p.type == "implements_interfaces":
                p = p.parent
            k.say("gql-implements" if p is not None and p.type == "object_type_definition" and n.parent.type == "implements_interfaces" else "gql", name, line_of(n))
        elif n.type.endswith("_type_extension") and (name := child(n, "name")) is not None:
            k.say("gql", text_of(name), line_of(n))
        elif n.type == "fragment_spread":
            k.say("gql-fragment", text_of(child(n, "fragment_name")), line_of(n))


def _proto(k: Notes) -> None:
    for n in walk(k.root):
        if n.type == "package":
            k.more["package"] = text_of(child(n, "full_ident")).strip()
        elif n.type == "import" and any(c.type == "public" for c in n.children):
            k.more["public"] = [*k.more.get("public", ()), text_of(n.child_by_field_name("path")).strip("\"'")][:200]
        elif n.type == "message_or_enum_type":
            k.say("proto", re.sub(r"\s", "", text_of(n)), line_of(n))
        elif n.type == "extend" and (name := child(n, "full_ident", "message_or_enum_type")) is not None:
            k.say("proto", re.sub(r"\s", "", text_of(name)), line_of(name), owner=-1)
    k.more.setdefault("package", "")


# ---- one file: Dockerfile -----------------------------------------------------------------------------
_VAR = re.compile(r"(?<!\\)\$(?:\{([A-Za-z_]\w*)|([A-Za-z_]\w*))")


def _instructions(text: str) -> Iterator[tuple[str, list[tuple[int, str]]]]:
    """(instruction, its lines with their numbers). Comments and texts given with ``<<EOF`` are left out."""
    escape = "`" if re.match(r"(?i)\s*#\s*escape\s*=\s*`", text) else "\\"
    current: list[tuple[int, str]] = []
    until: list[str] = []
    for i, raw in enumerate(text.splitlines()[:20_000], 1):
        if until:
            if raw.strip() == until[0]:
                until.pop(0)
            continue
        if raw.lstrip().startswith("#") or not raw.strip():
            continue
        more = raw.rstrip().endswith(escape)
        current.append((i, raw.rstrip().removesuffix(escape) if more else raw))
        if more:
            continue
        m = re.match(r"\s*([A-Za-z]+)\s", current[0][1] + " ")
        if m:
            what = m[1].upper()
            yield what, current
            if what in ("RUN", "COPY", "ADD"):
                until = [x for _, ln in current for x in re.findall(r"<<-?[\"']?([A-Za-z_]\w*)", ln)][:20]
        current = []


def _dockerfile(k: Notes) -> None:
    out, text = k.out, k.src[:400_000].decode("utf-8", "replace")
    stage_at = {s.start_line: i for i, s in enumerate(out.symbols) if s.kind == "stage"}
    first: dict[str, int] = {}                          # before the first FROM: only FROM lines see these
    scope, stages = first, []                           # stages: (name, symbol, what is set in it)
    inside: int | None = None
    lines = text.count("\n") + (not text.endswith("\n"))
    for what, rows in _instructions(text):
        start, whole = rows[0][0], " ".join(ln.strip() for _, ln in rows)
        rest = re.sub(r"^\s*\w+\s*", "", whole)
        if what == "FROM":
            image = re.sub(r"^(?:--\S+\s+)*", "", rest).split()
            if inside is not None:
                out.symbols[inside].end_line = max(out.symbols[inside].start_line, start - 1)
            inside = stage_at.get(start)
            _docker_uses(k, rows, first, inside)
            base = next((x for x in reversed(stages) if image and x[0] == image[0].lower()), None)
            if base and base[1] is not None and inside is not None:
                k.say("stage", image[0], start, base[1], owner=inside)
            scope = dict(base[2]) if base else {}
            stages.append((image[2].lower() if len(image) > 2 and image[1].lower() == "as" else "", inside, scope))
            continue
        for m in re.finditer(r"--from=([\w.-]+)|\bfrom=([\w.-]+)" if what == "RUN" else r"--from=([\w.-]+)", whole) if what in ("COPY", "RUN", "ADD") else ():
            name = m[1] or m[2]
            earlier = stages[:-1]
            hit = next((x for x in reversed(earlier) if x[0] == name.lower()), None) or (earlier[int(name)] if name.isdecimal() and int(name) < len(earlier) else None)
            if hit and hit[1] is not None:
                k.say("stage", name, next((i for i, ln in rows if f"from={name}" in ln), start), hit[1])
        if what not in ("CMD", "ENTRYPOINT") or not rest.startswith("["):  # a list is not read by a shell
            _docker_uses(k, rows, scope, inside if inside is not None else -1, whole if what == "RUN" else "")
        if what in ("ARG", "ENV"):
            _docker_names(k, what, rows, scope, first, inside)
        elif what in ("COPY", "ADD") and "--from=" not in whole and "<<" not in whole:
            _copied(k, start, re.sub(r"^(?:--\S+\s+)+", "", rest))
    if inside is not None:
        out.symbols[inside].end_line = max(out.symbols[inside].start_line, lines)


def _docker_uses(k: Notes, rows: list[tuple[int, str]], scope: dict[str, int], owner: int | None, shell: str = "") -> None:
    own = set(re.findall(r"\b([A-Za-z_]\w*)=", shell)) | set(re.findall(r"\b(?:for|read|read -r)\s([A-Za-z_]\w*)", shell))  # the shell sets its own
    for i, ln in rows if scope else ():
        for m in _VAR.finditer(re.sub(r"'[^']*'", "", ln)):
            name = m[1] or m[2]
            if name in scope and name not in own:
                k.say("docker-variable", name, i, scope[name], owner=-1 if owner is None else owner)


def _docker_names(k: Notes, what: str, rows: list[tuple[int, str]], scope: dict[str, int], first: dict[str, int], parent: int | None) -> None:
    for at, (i, ln) in enumerate(rows):
        body = re.sub(r"^\s*(?i:ARG|ENV)\s+", "", ln) if at == 0 else ln
        bare = re.sub(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", lambda m: "x" * len(m[0]), body)
        names = re.findall(r"(?:^|\s)([A-Za-z_]\w*)(?=[=\s]|$)" if what == "ARG" else r"(?:^|\s)([A-Za-z_]\w*)(?==)", bare)
        if what == "ENV" and at == 0 and not names:  # ENV NAME a value without an equals sign
            names = re.findall(r"^\s*([A-Za-z_]\w*)(?=\s|$)", bare)
        for name in names[:200]:
            idx = k.add(name, "variable", i, i, f"{what} {body.strip()}", parent)
            if idx < 0:
                continue
            if what == "ARG" and scope is not first and name in first and f"{name}=" not in bare:
                k.say("docker-variable", name, i, first[name], owner=idx)  # it takes the value given before the first stage
            scope[name] = idx


def _copied(k: Notes, line: int, rest: str) -> None:
    items = re.findall(r"\"((?:\\.|[^\"\\])*)\"", rest) if rest.startswith("[") else rest.split()
    for x in items[:-1][:60]:
        if not re.search(r"[*?$\[\]<>]|://", x) and re.search(r"\w", x):
            k.say("copy", x.strip("\"'"), line)


# ---- one file: YAML and JSON ----------------------------------------------------------------------------
def _pairs(n) -> list[tuple[str, object, object]]:  # noqa: ANN001
    """(key, value, the whole entry) of a mapping in YAML or JSON."""
    out = []
    for c in n.named_children:
        if c.type in ("block_mapping_pair", "flow_pair", "pair"):
            out.append((text_of(c.child_by_field_name("key")).strip("\"'"), c.child_by_field_name("value"), c))
    return out


def _mapping(n):  # noqa: ANN001, ANN202
    """The mapping that a value holds, past anchors and wrappers."""
    for _ in range(6):
        if n is None or n.type in ("block_mapping", "flow_mapping", "object"):
            return n
        n = child(n, "block_node", "block_mapping", "flow_node", "flow_mapping", "object", "document", "stream")
    return None


def _schemas(k: Notes) -> None:
    """``components.schemas.Order`` of OpenAPI. Two levels of keys are symbols already; what stands below ``components`` is what others point to."""
    top = {s.name: i for i, s in reversed(list(enumerate(k.out.symbols))) if s.kind == "key" and s.parent is None}
    if "components" not in top:
        return
    groups = {s.name: i for i, s in enumerate(k.out.symbols) if s.kind == "key" and s.parent == top["components"]}
    parts = next((v for key, v, _ in _pairs(_mapping(k.root) or k.root) if key == "components"), None)
    for group, value, _ in _pairs(_mapping(parts) or k.root) if parts is not None else ():
        if group in groups and (inner := _mapping(value)) is not None:
            for name, _, whole in _pairs(inner):
                k.at(whole, name, "key", groups[group])


def _json(k: Notes) -> None:
    if b'"components"' in k.src:
        _schemas(k)
    if b'"$ref"' not in k.src:
        return
    for n in walk(k.root):
        if n.type == "pair" and text_of(n.child_by_field_name("key")) == '"$ref"' and (v := n.child_by_field_name("value")) is not None and v.type == "string":
            k.say("pointer", text_of(v).strip('"'), line_of(n))


def _helm(k: Notes) -> None:
    """``{{ .Values.image.tag }}`` and ``{{ include "shop.labels" . }}`` in the templates of a chart, and the named templates themselves."""
    seen = set()
    for i, raw in enumerate(k.src.decode("utf-8", "replace").splitlines()[:20_000], 1):
        for m in re.finditer(r"\.Values\.([\w]+(?:\.[\w]+)*)", raw):
            if m[1] not in seen:  # the first place stands for all of them
                seen.add(m[1])
                k.say("helm-value", m[1], i)
        for m in re.finditer(r"\b(?:include|template)\s+\"([\w.\-/]+)\"", raw):
            k.say("helm-include", m[1], i)
        if m := re.search(r"\{\{-?\s*define\s+\"([\w.\-/]+)\"", raw):
            k.out.symbols.append(Symbol(m[1], "section", i, i, signature=raw.strip()[:120], name_line=i, meta={"helm": True}))


def _yaml(k: Notes) -> None:
    src = k.src
    if b"{{" in src and re.search(rb"\.Values\.|\b(?:include|define)\s+\"", src):
        _helm(k)
    if b"components:" in src:
        _schemas(k)
    refs, anchors = b"$ref" in src, b"&" in src
    if refs or anchors:
        known: dict[str, int] = {}
        for n in walk(k.root):
            t = n.type
            if t == "document":
                known = {}
            elif t == "anchor" and anchors:
                name = text_of(child(n, "anchor_name"))
                holder = n.parent
                if holder is not None and (idx := k.at(holder, name, "variable")) >= 0:
                    known[name] = idx
            elif t == "alias" and (name := text_of(child(n, "alias_name"))) in known:
                pair = n.parent.parent if n.parent is not None else None
                merged = pair is not None and pair.type == "block_mapping_pair" and text_of(pair.child_by_field_name("key")) == "<<"
                k.say("merge" if merged else "alias", name, line_of(n), known[name])
            elif refs and t in ("block_mapping_pair", "flow_pair") and text_of(n.child_by_field_name("key")).strip("\"'") == "$ref":
                k.say("pointer", text_of(n.child_by_field_name("value")).strip("\"' "), line_of(n))
    head = {s.name for s in k.out.symbols if s.kind == "key" and s.parent is None}
    if "services" in head or "jobs" in head or "runs" in head:
        _workflow(k, head)


def _workflow(k: Notes, head: set[str]) -> None:
    from .configuring import _list, yaml_items
    top = {s.name: i for i, s in enumerate(k.out.symbols) if s.kind == "key" and s.parent is None}
    under = lambda name: {s.name: i for i, s in enumerate(k.out.symbols) if s.kind == "key" and s.parent == top.get(name, -5)}  # noqa: E731
    text = k.src[:400_000].decode("utf-8", "replace")
    if "services" in head:
        services = under("services")
        for path, value, line in yaml_items(text) if "depends_on" in text else ():
            if len(path) in (3, 4) and path[0] == "services" and path[2] == "depends_on":
                for name in _list(value) or ([path[3]] if len(path) == 4 and path[3] != "-" else [value]):
                    if name in services and path[1] in services and name != path[1]:
                        k.say("service", name, line, services[name], owner=services[path[1]])
        return
    if not re.search(r"^\s*(?:- )?(?:uses|needs|runs-on)\s*:", text, re.M):
        return
    jobs = under("jobs")
    for path, value, line in yaml_items(text):
        if not value or "\n" in value:
            continue
        if path[-1] == "uses" and path[0] in ("jobs", "runs") and value.startswith("./"):
            k.say("uses", value, line)
        elif path[0] != "jobs" or len(path) < 3 or path[1] not in jobs:
            continue
        elif path[2] == "needs" and len(path) < 5:
            for name in _list(value) or [value]:
                if name in jobs:
                    k.say("job", name, line, jobs[name], owner=jobs[path[1]])
        elif "needs." in value and ("${{" in value or path[-1] == "if"):
            for name in dict.fromkeys(re.findall(r"\bneeds\.([\w-]+)", value)):
                if name in jobs:
                    k.say("job", name, line, jobs[name], owner=jobs[path[1]])


# ---- one file: XML and INI --------------------------------------------------------------------------------
_XML_REFS = {"ref", "bean", "refid", "idref", "parent", "depends-on"}
_XSD = {"type", "ref", "base"}


def _xml(k: Notes) -> None:
    if re.search(rb"<svg[\s>]", k.src[:2000]):  # drawings have hundreds of names that nobody looks for
        return
    schema = re.search(rb"<(?:\w+:)?schema[\s>]", k.src[:4000]) is not None
    maven = re.search(rb"<project[\s>]", k.src[:4000]) is not None and b"<module>" in k.src
    parent: dict[int, int] = {}  # element -> symbol around it
    for n in walk(k.root):
        if n.type != "element":
            continue
        above, p = None, n.parent
        while p is not None:
            if p.id in parent:
                above = parent[p.id]
                break
            p = p.parent if p.type != "element" else None
        tag = child(n, "STag", "EmptyElemTag")
        if tag is None:
            continue
        name = text_of(child(tag, "Name"))
        bare = name.rsplit(":", 1)[-1]
        given = {text_of(child(a, "Name")): (text_of(child(a, "AttValue"))[1:-1], line_of(a)) for a in tag.named_children[:60] if a.type == "Attribute"}
        own = given.get("id") or given.get("android:id") or (given.get("name") if bare not in ("property", "constructor-arg", "attribute", "param", "entry", "arg") or schema else None)
        idx = k.at(n, re.sub(r"^@\+?(?:\w+:)?id/", "", own[0]), "element", above) if own and own[0].strip() else -1
        if idx >= 0 or above is not None:
            parent[n.id] = idx if idx >= 0 else above
        else:
            parent[n.id] = None
        for key, (value, line) in given.items():
            if key == "resource" and bare in ("import", "mapper") or key == "schemaLocation" and bare in ("include", "import", "redefine") or key == "Project" and bare == "Import" or key == "Include" and bare == "ProjectReference":
                k.say("xml-file", value.replace("\\", "/"), line)
            elif schema and key in _XSD:
                k.say("xml-id", value.rsplit(":", 1)[-1], line)
            elif not schema and key in _XML_REFS:
                for x in re.split(r"[,\s]+", value)[:20]:
                    k.say("xml-id", x, line)
        if maven and bare == "module" and (inner := child(n, "content")) is not None and re.fullmatch(r"[\w./-]+", text_of(inner).strip()):
            k.say("xml-file", f"{text_of(inner).strip()}/pom.xml", line_of(n))


def ini(out: ParsedFile, text: str) -> None:
    """Sections and keys of an INI or .properties file. Called for files without a grammar."""
    k = Notes(out, text.encode())
    section, block, keys = None, "", {}
    lines = text.splitlines()[:20_000]
    if any(ln.rstrip().endswith("{") for ln in lines if "=" not in ln):  # nginx and similar: blocks, not settings
        return
    uses: list[tuple[str, str, int, int]] = []
    going_on = False
    for i, raw in enumerate(lines, 1):
        ln = raw.strip()[:2000]
        if not ln or ln[0] in "#;!":
            continue
        if ln[0] == "[" and ln.endswith("]"):
            block = ln[1:-1].strip()
            if section is not None:
                out.symbols[section].end_line = i - 1
            idx = k.add(block, "section", i, i, ln)
            section = idx if idx >= 0 else None
            going_on = False
            continue
        m = None if going_on else re.match(r"([\w][\w.\-/]*)[ \t]{0,40}([=:])", ln)
        if m and (m[2] == "=" or section is None and "." in m[1]):
            idx = k.add(m[1], "key", i, i, ln, section)
            if idx >= 0:
                keys.setdefault((block, m[1]), idx)
        owner = keys.get((block, m[1]), -1) if m else -1
        for x in re.finditer(r"\$\{([\w.\-]+)(?::([\w.\-]+)(?=\}))?|%\(([\w.\-]+)\)s", ln):
            uses.append((block, x[3] or x[1], i, owner) if x[3] or not x[2] else (f"{x[1]}\n{x[2]}", x[1], i, owner))
        going_on = ln.endswith("\\")
    if section is not None:
        out.symbols[section].end_line = max(out.symbols[section].start_line, len(lines))
    for where, name, line, owner in uses:
        there, _, key = where.partition("\n")
        hit = keys.get((there, key)) if key and (there, key) in keys else None  # ${section:key}
        hit = hit if hit is not None else next((keys[(b, name)] for b in (there if not key else block, "DEFAULT", "") if (b, name) in keys), None)
        k.say("setting", key if key and hit is not None and out.symbols[hit].name == key else name, line, -1 if hit is None else hit, owner=owner)
    k.close()


# ---- one file: styles and the pages that use them ------------------------------------------------------------
_ANIMATION = re.compile(r"^(?:-\w+-)?animation(?:-name)?$")


def _css(k: Notes) -> None:
    selectors = [i for i, s in enumerate(k.out.symbols) if s.kind == "selector"]
    names: dict[str, list[int]] = defaultdict(list)
    frames: dict[str, int] = {}
    classes: dict[str, list[int]] = {}
    asked: list[tuple[str, str, int, int]] = []
    rules, seen, outer = [], 0, -1  # the outline holds one selector per rule, in the order of the source, and none for rules inside rules
    for n in walk(k.root):
        t = n.type
        if t == "rule_set" and n.start_byte >= outer:
            idx = selectors[seen] if seen < len(selectors) and k.out.symbols[selectors[seen]].start_line == line_of(n) else -1
            seen, outer = seen + 1, n.end_byte
            rules.append((n, idx))
            for alone in child(n, "selectors").named_children if child(n, "selectors") is not None and idx >= 0 else ():
                whole = text_of(alone)[:300]
                for c in walk(alone, 400):
                    if c.type == "class_selector" and (name := text_of(child(c, "class_name"))):
                        rank = 0 if whole == f".{name}" else 1 if whole.startswith(f".{name}") else 2
                        if (name not in classes or rank < classes[name][1]) and (len(classes) < MAX_ROWS or name in classes):
                            classes[name] = [idx, rank]
        elif t == "declaration":
            name = text_of(child(n, "property_name"))
            if name.startswith("--"):
                around = rules[-1][1] if rules and n.end_byte <= rules[-1][0].end_byte else -1
                if (idx := k.at(n, name, "variable", around if around >= 0 else None)) >= 0:
                    names[name].append(idx)
            elif _ANIMATION.match(name):
                asked += [("keyframes", text_of(v), line_of(v), -1) for v in n.named_children if v.type == "plain_value"]
        elif t == "keyframes_statement":
            name = text_of(child(n, "keyframes_name"))
            if (idx := k.at(n, name, "element")) >= 0:
                frames[name] = idx
        elif t == "call_expression" and text_of(child(n, "function_name")) == "var" and (box := child(n, "arguments")) is not None and box.named_child_count:
            asked.append(("css-variable", text_of(box.named_children[0]), line_of(n), rules[-1][1] if rules and n.end_byte <= rules[-1][0].end_byte else -1))
    whole = {name: next((i for i in found if _for_all(k.out.symbols, i)), found[0]) for name, found in names.items()}
    for sort, name, line, rule in asked:
        if sort == "css-variable" and name.startswith("--"):
            found = names.get(name, ())
            if len(found) < 2:
                k.say(sort, name, line, found[0] if found else -1)
            elif (idx := next((i for i in found if rule >= 0 and k.out.symbols[i].parent == rule), whole[name] if _for_all(k.out.symbols, whole[name]) else -1)) >= 0:
                k.say("css-again", name, line, idx)
        elif sort == "keyframes" and re.fullmatch(r"-?[A-Za-z_][\w-]*", name) and name not in _EASING:
            k.say(sort, name, line, frames.get(name, -1))
    if names:
        k.more["variables"] = dict(list(whole.items())[:MAX_ROWS])
        k.more["repeated"] = [name for name, found in names.items() if len(found) > 1][:MAX_ROWS]
    if frames:
        k.more["keyframes"] = frames
    if classes:
        k.more["classes"] = {name: idx for name, (idx, _) in classes.items()}


def _for_all(symbols: list[Symbol], idx: int) -> bool:
    """Whether a custom property is set for the whole page. One that is set inside a rule changes the value for that part only."""
    up = symbols[idx].parent
    return up is None or re.match(r"(?::root|html|body|:host|\*)", symbols[up].name) is not None


_EASING = {"ease", "linear", "infinite", "none", "forwards", "backwards", "both", "normal", "reverse", "alternate", "running", "paused", "inherit", "initial", "unset", "revert", "auto", "ease-in", "ease-out", "ease-in-out", "alternate-reverse", "step-start", "step-end"}


def _html(k: Notes) -> None:
    if b"class" not in k.src:
        return
    for n in walk(k.root):
        if n.type == "attribute" and text_of(child(n, "attribute_name")).lower() == "class":
            _words(k, child(n, "quoted_attribute_value", "attribute_value"))


def _words(k: Notes, value) -> None:  # noqa: ANN001
    if value is None or value.end_byte - value.start_byte > 4000:
        return
    for i, ln in enumerate(text_of(value).strip("\"'").split("\n")):
        for name in dict.fromkeys(ln.split()):
            if re.fullmatch(r"-?[A-Za-z_][\w-]*", name):
                k.say("class", name, line_of(value) + i)


def _jsx(k: Notes) -> None:
    modules = {a for i in k.out.imports if re.search(r"\.module\.(?:css|scss|sass|less)$", i.module) for a in i.aliases}
    if b"className" not in k.src and not modules:
        return
    for n in walk(k.root):
        if n.type == "jsx_attribute" and n.named_child_count > 1 and text_of(n.named_children[0]) in ("className", "class"):
            v = n.named_children[1]
            if v.type == "jsx_expression" and v.named_child_count == 1:
                v = v.named_children[0]
            if v.type == "string":
                _words(k, v)
        elif modules and n.type in ("member_expression", "subscript_expression") and (base := text_of(n.child_by_field_name("object"))[:80]) in modules:
            name = text_of(n.child_by_field_name("property") or n.child_by_field_name("index")).strip("\"'`")
            if re.fullmatch(r"[\w-]+", name) and (n.type == "member_expression" or n.child_by_field_name("index").type == "string"):
                k.say("css-module", f"{base} {name}", line_of(n))


# ---- one file: Prisma, SQL and Markdown ------------------------------------------------------------------------
def _prisma(k: Notes) -> None:
    lines = k.src.decode("utf-8", "replace").splitlines()
    plain = {"Int", "String", "Boolean", "DateTime", "Float", "Json", "Decimal", "BigInt", "Bytes", "Unsupported"}
    for i, s in enumerate(k.out.symbols[:]):
        if s.kind == "model":
            for at in range(s.start_line, min(s.end_line, len(lines))):
                if (m := re.match(r"\s*[A-Za-z_]\w*[ \t]{1,80}([A-Za-z_]\w*)(?=[\s\[?]|$)", lines[at])) and m[1] not in plain:
                    k.say("prisma", m[1], at + 1, owner=i)


def _sql(k: Notes) -> None:
    out, by_line = k.out, defaultdict(list)
    for i, s in enumerate(out.symbols):
        by_line[(s.start_line, s.name)].append(i)
    known = {(s.start_line, s.name): i for i, s in enumerate(out.symbols)}
    for statement in walk(k.root, 50_000):
        if statement.type != "statement" or statement.parent is not None and statement.parent.type not in ("program", "ERROR"):
            continue
        made = statement.named_children[0] if statement.named_child_count else None
        if made is None:
            continue
        t, owner = made.type, -1
        first = child(made, "object_reference")
        name = _table(first)
        if t == "create_trigger":
            owner = k.at(made, name, "trigger")
        elif t in ("create_view", "create_materialized_view", "create_function", "create_table"):
            owner = known.get((line_of(made), text_of(first).strip('"`[]')), -1)
        hidden = {text_of(child(c, "identifier")).strip('"`[]').lower() for c in walk(statement, 20_000) if c.type == "cte"}
        for n in walk(statement, 60_000):
            if n.type == "literal" and t == "create_function" and n.parent.type == "function_body":
                body = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text_of(n)[:20_000], flags=re.S)
                for m in re.finditer(r"\b(FROM|JOIN|INTO|UPDATE)\s+(?:\w+\.)?[\"`]?(\w+)", body, re.I):
                    k.say("sql-text-write" if m[1].upper() in ("INTO", "UPDATE") else "sql-text", m[2], line_of(n) + body.count("\n", 0, m.start(2)), owner=owner)
            if n.type != "object_reference" or n.parent is None:
                continue
            use, p, target = "", n.parent, _table(n)
            before = n.prev_named_sibling if p.type in ("column_definition", "constraint", "create_trigger") else None
            if p.type in ("column_definition", "constraint") and before is not None and before.type == "keyword_references":
                column = text_of(p.child_by_field_name("name")) if p.type == "column_definition" else re.sub(r"[()\s]+", " ", text_of(child(p, "ordered_columns"))).strip()
                after = n.next_named_sibling
                theirs = text_of(after) if after is not None and after.type == "identifier" else ""
                k.say("sql-key", f"{target} {column.strip(chr(34) + '`')} {theirs}".strip()[:MAX_NAME], line_of(n), owner=owner)
                continue
            if target.lower() in hidden:
                continue
            if p.type == "relation":
                use = "sql"
            elif p.type in ("insert", "update", "delete") or p.type == "from" and p.prev_named_sibling is not None and p.prev_named_sibling.type == "delete":
                use = "sql-write"
            elif p.type == "create_trigger" and n != first:
                use = "sql-function" if before is not None and before.type in ("keyword_function", "keyword_procedure") else "sql-on" if before is not None and before.type == "keyword_on" else ""
            elif p.type == "alter_table" and n == first:
                use = "sql-on"
            if p.type == "relation" and p.parent is not None and p.parent.type == "update":
                use = "sql-write"
            if use:
                k.say(use, target, line_of(n), owner=owner)


def _table(n) -> str:  # noqa: ANN001
    """The name without its schema."""
    return text_of(n.child_by_field_name("name") or n).strip('"`[]') if n is not None else ""


_LINK = re.compile(r"\]\(<?([^()\s<>]{1,300})")


def _markdown(k: Notes) -> None:
    for n in walk(k.root):
        if n.type == "link_reference_definition":
            _to(k, text_of(child(n, "link_destination")), line_of(n))
        elif n.type in ("inline", "pipe_table_cell"):
            for i, ln in enumerate(text_of(n)[:200_000].split("\n")):
                if "](" in ln:
                    for m in _LINK.finditer(re.sub(r"`[^`]*`", lambda c: " " * len(c[0]), ln)):
                        _to(k, m[1], line_of(n) + i)


def _to(k: Notes, target: str, line: int) -> None:
    if target and not re.match(r"[a-z][\w+.-]*:|//|[{$]", target, re.I):
        k.say("link", target, line)


NOTES: dict[str, Callable[[Notes], None]] = {
    "terraform": _hcl, "hcl": _hcl, "graphql": _graphql, "proto": _proto, "dockerfile": _dockerfile, "yaml": _yaml, "json": _json, "xml": _xml, "css": _css, "html": _html,
    "prisma": _prisma, "sql": _sql, "markdown": _markdown, **dict.fromkeys(_JSX, _jsx),
}


def finish(out: ParsedFile, src: bytes, root: object) -> None:
    """Called once for each parsed file, when its symbols are known."""
    if note := NOTES.get(out.language):
        k = Notes(out, src, root)
        note(k)
        k.close()


# ---- all files -------------------------------------------------------------------------------------------------
def link_config(k: Linker) -> None:
    _Links(k).run()


_HOW = {  # sort -> (relationship, how it was found, label), for places that their own file settles
    "stage": ("references", "stage of this Dockerfile", "stage"), "docker-variable": ("references", "set in this Dockerfile", ""), "alias": ("references", "anchor in this file", "alias"), "merge": ("references", "anchor in this file", "merged in"),
    "service": ("references", "service of this file", "starts after"), "job": ("references", "job of this workflow", "needs"), "setting": ("references", "key of this file", ""), "css-variable": ("references", "set in this file", ""),
    "css-again": ("references", "set in this file, more than once", ""),
    "keyframes": ("references", "animation of this file", "plays"),
}


class _Links:
    def __init__(self, k: Linker):
        self.k = k
        self.notes: dict[str, dict] = {p: w for p, pf in k.files.items() for w in pf.wires if w["kind"] == "mentions"}
        self.seen: set[tuple] = set()
        self.imported: dict[str, dict[str, float]] = defaultdict(dict)
        for e in k.out.edges:
            if e.kind == "imports" and e.dst_file:
                self.imported[e.src_file][e.dst_file] = max(e.confidence, self.imported[e.src_file].get(e.dst_file, 0))
        self.names: dict[str, dict[str, list[SymRef]]] = {}   # language -> name -> definitions
        self.folders: dict[str, dict[str, list[SymRef]]] = {}
        self.slugs: dict[str, dict[str, int]] = {}
        self.pointers: dict[str, dict[tuple[int | None, str], int]] = {}
        self.sheets: dict[str, dict[str, int]] = {}
        self.reach: dict[str, list[str]] = {}

    def run(self) -> None:
        for path, w in self.notes.items():
            for sort, name, line, owner, target in w["rows"]:
                src = (path, owner) if owner >= 0 else None
                if target >= 0:
                    kind, how, label = _HOW[sort]
                    self.row(kind, src, path, (path, target), line, {"css-variable": 0.95, "css-again": 0.8}.get(sort, 1.0), how, label or name)
                elif step := getattr(self, "_" + sort.split("-")[0], None):
                    step(path, src, sort, name, line, w)

    def row(self, kind: str, src: SymRef | None, path: str, dst: SymRef | str, line: int, conf: float, how: str, label: str) -> None:
        file, ref = (dst, None) if isinstance(dst, str) else (dst[0], dst)
        key = (kind, path, src, file, ref, line)
        if key in self.seen or src is not None and src == ref or ref is None and file == path:
            return
        self.seen.add(key)
        self.k.out.edges.append(Edge(kind, path, file, src, ref, line, conf, how[:80], label[:300]))

    def imports(self, path: str, file: str, line: int, conf: float, how: str, label: str) -> None:
        if file != path and file not in self.imported[path]:
            self.imported[path][file] = conf
            self.k.out.edges.append(Edge("imports", path, file, line=line, confidence=conf, provenance=how, label=label[:300]))

    # -- helpers
    def defined(self, language: str, kinds: set[str] | None = None) -> dict[str, list[SymRef]]:
        """Every definition with a name, in files of one language."""
        if language not in self.names:
            found: dict[str, list[SymRef]] = defaultdict(list)
            for p, pf in self.k.files.items():
                if pf.language == language:
                    for i, s in enumerate(pf.symbols):
                        if s.kind not in ("variable", "key", "selector", "element") and (kinds is None or s.kind in kinds):
                            found[s.name.lower() if language == "sql" else s.name].append((p, i))
            self.names[language] = found
        return self.names[language]

    def nearest(self, path: str, found: list[SymRef]) -> tuple[SymRef, bool] | None:
        """The definition that belongs to a place, and whether it is the only one. None when several are equally near."""
        k, files = self.k, {}
        for ref in found:
            if ref[0] != path and k.same_program(ref[0], path):
                files.setdefault(ref[0], ref)
        if len(files) <= 1:
            return next(((ref, True) for ref in files.values()), None)
        if len(files) > 200:
            return None
        home = path.split("/")[:-1]
        steps = {p: _shared(home, p.split("/")[:-1]) for p in files}
        best = max(steps.values())
        near = [p for p, n in steps.items() if n == best]
        return (files[near[0]], False) if len(near) == 1 and best else None

    def beside(self, path: str, target: str) -> str | None:
        p = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
        return p if p in self.k.paths else None

    # -- Terraform
    def _module(self, folder: str, suffixes: tuple[str, ...] = (".tf",)) -> dict[str, list[SymRef]]:
        """Names of one folder, which is one module."""
        key = folder + "\n" + suffixes[0]
        if key not in self.folders:
            found: dict[str, list[SymRef]] = defaultdict(list)
            for p in self.k.by_dir.get(folder, ()):
                if p.endswith(suffixes) and not re.search(r"(?:^|[/_])override\.tf$", p):
                    for i, s in enumerate(self.k.files[p].symbols):
                        if s.kind in ("block", "variable"):
                            found[s.name].append((p, i))
            self.folders[key] = found
        return self.folders[key]

    def _tf(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        k, folder = self.k, posixpath.dirname(path)
        if not path.endswith((".tf", ".tfvars", ".pkr.hcl")):  # other HCL files stand alone
            here = [(path, i) for i, s in enumerate(k.files[path].symbols) if s.name == name and s.kind in ("block", "variable")]
            if sort == "tf" and len(here) == 1:
                self.row("references", src, path, here[0], line, 1.0, "same file", name)
            return
        scope = self._module(folder, (".pkr.hcl",) if path.endswith(".pkr.hcl") else (".tf",))
        if sort == "tf":
            if len(hit := scope.get(name, ())) == 1:
                self.row("references", src, path, hit[0], line, 1.0, "same module folder", name.removeprefix("resource."))
        elif sort == "tf-value":
            if path.endswith(".tfvars") and len(hit := scope.get(f"var.{name}", ())) == 1:
                loaded = re.search(r"(?:^|/)terraform\.tfvars$|\.auto\.tfvars$", path) is not None
                self.row("references", None, path, hit[0], line, 0.95 if loaded else 0.9, "sets a variable of this module", name)
        else:
            module, _, rest = name.partition(" ")
            source = rest if sort == "tf-source" else self._source_of(folder, module)
            if not source:
                return
            home = posixpath.normpath(posixpath.join(folder, source))
            home = "" if home == "." else home
            if sort == "tf-source":
                for p in [p for p in k.by_dir.get(home, ()) if p.endswith(".tf")][:40]:
                    self.imports(path, p, line, 1.0, "folder of the module", source)
            elif len(hit := self._module(home).get(("output." if sort == "tf-output" else "var.") + rest, ())) == 1:
                self.row("references", src, path, hit[0], line, 1.0, f"{'output' if sort == 'tf-output' else 'argument'} of the module {module}", rest)

    def _source_of(self, folder: str, module: str) -> str:
        """The folder that a module call names, when exactly one call here has this name."""
        key = folder + "\nsources"
        if key not in self.folders:
            found: dict[str, list] = defaultdict(list)
            for p in self.k.by_dir.get(folder, ()):
                for sort, name, *_ in self.notes[p]["rows"] if p in self.notes and p.endswith(".tf") else ():
                    if sort == "tf-source":
                        found[name.partition(" ")[0]].append(name.partition(" ")[2])
            self.folders[key] = found
        hit = self.folders[key].get(module, ())
        return hit[0] if len(hit) == 1 else ""

    # -- Helm
    def _helm(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        k = self.k
        if "/templates/" not in f"/{path}":
            return
        chart = path[: f"/{path}".index("/templates/")]
        if sort == "helm-include":
            found = [(p, i) for p, pf in k.files.items() if p.startswith(chart) and "/templates/" in f"/{p}" and pf.language == "yaml" for i, s in enumerate(pf.symbols) if s.meta.get("helm") and s.name == name]
            if len(found) == 1:
                self.row("references", src, path, found[0], line, 1.0, "named template of this chart", name)
            return
        values = posixpath.join(chart, "values.yaml")
        if values not in k.paths:
            return
        symbols, at = k.files[values].symbols, None
        for step in name.split("."):  # as far as the file says something about it
            below = next((i for i, s in enumerate(symbols) if s.parent == at and s.name == step), None)
            if below is None:
                break
            at = below
        if at is not None:
            self.row("configures", (values, at), values, path, symbols[at].start_line, 1.0, f"read in line {line} of the template", name)
            self.row("references", src, path, (values, at), line, 1.0, "value of this chart", name)

    # -- GraphQL and Protocol Buffers
    def _gql(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        wanted = {"fragment"} if sort == "gql-fragment" else {"type", "interface", "enum"}
        symbols = self.k.files
        found = [r for r in self.defined("graphql").get(name, ()) if symbols[r[0]].symbols[r[1]].kind in wanted]
        kind, label = ("implements", name) if sort == "gql-implements" else ("references", name)
        if here := [r for r in found if r[0] == path]:
            if len(here) == 1:
                self.row(kind, src, path, here[0], line, 1.0, "same file", label)
        elif hit := self.nearest(path, found):
            near = _shared(path.split("/")[:-1], hit[0][0].split("/")[:-1]) or "/" not in path or "/" not in hit[0][0]
            self.row(kind, src, path, hit[0], line, 0.95 if hit[1] and near else 0.8, "only definition in the schema files" if hit[1] else "nearest definition in the schema files", label)

    def _full_names(self, path: str) -> dict[str, int]:
        """Names of the messages and enums of a .proto file, as other files write them."""
        if path not in self.slugs:
            pf, out = self.k.files[path], {}
            package = self.notes.get(path, {}).get("package", "")
            for i, s in enumerate(pf.symbols):
                if s.kind in ("message", "enum"):
                    out.setdefault(".".join(filter(None, [package, *self._around(path, i), s.name])), i)
            self.slugs[path] = out
        return self.slugs[path]

    def _around(self, path: str, idx: int) -> list[str]:
        symbols, out, up = self.k.files[path].symbols, [], self.k.files[path].symbols[idx].parent
        while up is not None and len(out) < 60:
            out.insert(0, symbols[up].name)
            up = symbols[up].parent
        return out

    def _visible(self, path: str) -> list[str]:
        """What a .proto file sees: itself, what it imports, and what those pass on with ``import public``."""
        if path not in self.reach:
            out = dict.fromkeys([path, *(p for p in self.imported.get(path, ()) if self.k.files[p].language == "proto")])
            for p in (todo := list(out)[1:400]):
                for passed in self.notes.get(p, {}).get("public", ()):
                    new = [x for x in self.imported.get(p, ()) if x == passed or x.endswith("/" + passed)]
                    todo += [x for x in new if x not in out and len(out) < 400]
                    out |= dict.fromkeys(new)
            self.reach[path] = list(out)
        return self.reach[path]

    def _proto(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        inside = [*self._around(*src), self.k.files[path].symbols[src[1]].name] if src else []
        scope = [*filter(None, w.get("package", "").split(".")), *inside]
        tries = [name[1:]] if name.startswith(".") else [".".join([*scope[:n], name]) for n in range(len(scope), -1, -1)]
        for full in tries[:80]:
            hits = [(p, names[full]) for p in self._visible(path) if full in (names := self._full_names(p))]
            if hits:
                if len(hits) == 1 or hits[0][0] == path:
                    here = hits[0][0] == path
                    self.row("references", src, path, hits[0], line, 1.0 if here else 0.95, "same file" if here else "full name in an imported file", name)
                return

    # -- files that Docker and pipelines name
    def _contexts(self) -> dict[str, set[str]]:
        """Dockerfile -> the folders that Compose builds it in."""
        out: dict[str, set[str]] = defaultdict(set)
        for p, pf in self.k.files.items():
            for w in pf.wires:
                if w["kind"] == "service" and w["build"] and "://" not in w["build"] and "$" not in w["build"]:
                    context = posixpath.normpath(posixpath.join(posixpath.dirname(p), w["build"]))
                    out[posixpath.normpath(posixpath.join(context, w["dockerfile"] or "Dockerfile"))].add("" if context == "." else context)
        return out

    def _copy(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        if not hasattr(self, "contexts"):
            self.contexts = self._contexts()
        tail = posixpath.normpath(name.lstrip("/"))
        said = self.contexts.get(path, set())
        places = [posixpath.normpath(posixpath.join(folder, tail)) for folder in (sorted(said) or dict.fromkeys((posixpath.dirname(path), "")))]
        hits = [p for p in dict.fromkeys(places) if p in self.k.paths and p != path]
        if said and len(said) == 1 and hits:
            self.row("references", src, path, hits[0], line, 0.95, "in the folder that Compose builds", f"copies {name}")
        elif len(hits) == 1:
            self.row("references", src, path, hits[0], line, 0.8, "a file with this path; the folder it is built in is not stated", f"copies {name}")

    def _uses(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        root = path.partition(".github/")[0] if ".github/" in path else ""
        base = posixpath.normpath(posixpath.join(root, name.split("@")[0]))
        for p in (base, f"{base}/action.yml", f"{base}/action.yaml", f"{base}/Dockerfile"):
            if p in self.k.paths:
                self.imports(path, p, line, 1.0, "local action or workflow", name)
                return self.row("references", src, path, p, line, 1.0, "local action or workflow", name)
        return None

    # -- pointers, XML, settings
    def _pointer(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        file, _, inner = name.partition("#")
        home = path
        if file:
            if re.match(r"[a-z][\w+.-]*:|//", file, re.I) or (home := self.beside(path, file)) is None:
                return
            self.imports(path, home, line, 1.0, "file named in a $ref", file)
        steps = [x.replace("~1", "/").replace("~0", "~") for x in inner.strip("/").split("/")] if inner.strip("/") else []
        if steps and (idx := self._pointed(home, steps)) is not None:
            self.row("references", src, path, (home, idx), line, 1.0, "$ref to this place", name)
        elif home != path:
            self.row("references", src, path, home, line, 1.0, "$ref to this file", name)

    def _pointed(self, path: str, steps: list[str]) -> int | None:
        if path not in self.pointers:
            self.pointers[path] = {}
            for i, s in enumerate(self.k.files[path].symbols):
                if s.kind == "key":
                    self.pointers[path].setdefault((s.parent, s.name), i)
        at = None
        for x in steps[:20]:
            if (at := self.pointers[path].get((at, x))) is None:
                return None
        return at

    def _xml(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        if sort == "xml-file":
            hit = self.beside(path, re.sub(r"^(?:classpath\*?|file):/*", "", name)) if "$" not in name and "*" not in name else None
            if hit:
                self.imports(path, hit, line, 1.0, "relative path", name)
            return
        places = self._xml_ids(path).get(name, ())
        if len(places) == 1:
            return self.row("references", src, path, (path, places[0]), line, 1.0, "id in the same file", name)
        if not places:
            hits = [(p, ids[0]) for p in self.imported.get(path, ()) if p.endswith((".xml", ".xsd")) and len(ids := self._xml_ids(p).get(name, ())) == 1]
            if len(hits) == 1:
                self.row("references", src, path, hits[0], line, 0.95, "id in an imported file", name)
        return None

    def _xml_ids(self, path: str) -> dict[str, list[int]]:
        if path not in self.folders:
            found: dict[str, list[int]] = defaultdict(list)
            for i, s in enumerate(self.k.files[path].symbols):
                if s.kind == "element" and (s.parent is None or not path.endswith(".xsd")):
                    found[s.name].append(i)
            self.folders[path] = found
        return self.folders[path]

    def _setting(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        """``${key}`` in application-dev.properties that application.properties gives."""
        m = re.match(r"(.*/)?(application|bootstrap)[\w.-]*\.properties$", path)
        home = f"{m[1] or ''}{m[2]}.properties" if m else ""
        if home and home != path and home in self.k.files:
            hits = [i for i, s in enumerate(self.k.files[home].symbols) if s.kind == "key" and s.name == name]
            if len(hits) == 1:
                self.row("references", src, path, (home, hits[0]), line, 0.95, "key of the main settings file", name)

    # -- styles
    def _styles(self, path: str) -> list[str]:
        """Style sheets that a page or component loads, and those that they load."""
        out, todo = [], [p for p in self.imported.get(path, ()) if self.k.files[p].language in _STYLES]
        while todo and len(out) < 200:
            p = todo.pop(0)
            if p not in out:
                out.append(p)
                todo += [x for x in self.imported.get(p, ()) if self.k.files[x].language in _STYLES]
        return out

    def _shares_styles(self, sheet: str, path: str) -> bool:
        """Whether a style sheet that nothing here loads can still be meant: it stands near, or its name says that it is for all pages."""
        if not self.k.same_program(sheet, path):
            return False
        near = "/" not in sheet or "/" not in path or sheet.split("/")[0] == path.split("/")[0]
        return near or re.search(r"(?:^|[/_-])(?:globals?|themes?|tokens?|variables|vars|root|base|main|index|app|styles?)\.\w+$", sheet, re.I) is not None

    def _sheet(self, path: str) -> dict[str, int]:
        """Class -> the rule that says most about it."""
        if path not in self.sheets:
            found = self.notes.get(path, {}).get("classes")
            if found is None:
                found = {}
                for i, s in enumerate(self.k.files[path].symbols) if self.k.files[path].language in _STYLES else ():
                    if s.kind == "selector":
                        for name in re.findall(r"\.(-?[A-Za-z_][\w-]*)", s.name):
                            if name not in found or s.name == f".{name}":
                                found[name] = i
            self.sheets[path] = found
        return self.sheets[path]

    def _class(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        loaded = self._styles(path)
        for p in loaded:
            if name in self._sheet(p):
                return self.row("references", src, path, (p, self._sheet(p)[name]), line, 0.95, "class in a style sheet that is loaded here", name)
        if "css" not in self.names:
            self.names["css"] = defaultdict(list)
            for p, pf in self.k.files.items():
                for c, i in self._sheet(p).items() if pf.language in _STYLES and ".module." not in p else ():
                    self.names["css"][c].append((p, i))
        found = [r for r in self.names["css"].get(name, ()) if self._shares_styles(r[0], path)]
        if len(found) == 1:
            self.row("references", src, path, found[0], line, 0.7, "the only style sheet with this class", name)
        return None

    def _css(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        if sort == "css-module":
            alias, _, cls = name.partition(" ")
            home = self.k.bindings.get(path, {}).get(alias, ("", ""))[0]
            if home in self.k.files and cls in self._sheet(home):
                self.row("references", src, path, (home, self._sheet(home)[cls]), line, 1.0, "class of an imported style module", cls)
            return
        self._given(path, src, "variables", name, line, w)

    def _keyframes(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        self._given(path, src, "keyframes", name, line, w)

    def _given(self, path: str, src: SymRef | None, what: str, name: str, line: int, w: dict) -> None:
        """A custom property or an animation. Themes set the same property again, and then only running the page settles which one holds."""
        label = "plays" if what == "keyframes" else name
        if what not in self.names:
            self.names[what] = defaultdict(list)
            for p, note in self.notes.items():
                for n, i in note.get(what, {}).items():
                    self.names[what][n].append((p, i))
        found = [r for r in self.names[what].get(name, ()) if self.k.same_program(r[0], path)]
        loaded = [r for r in found if r[0] in self._styles(path)]
        if len(found) == 1 and (loaded or self._shares_styles(found[0][0], path) and _for_all(self.k.files[found[0][0]].symbols, found[0][1])):
            again = name in self.notes[found[0][0]].get("repeated", ())
            self.row("references", src, path, found[0], line, 0.95 if loaded and not again else 0.7, "set in a style sheet that is loaded here" if loaded else "the only style sheet that sets it", label)
        elif len(loaded) == 1:
            self.row("references", src, path, loaded[0], line, 0.8, "set in a style sheet that is loaded here, and in others", label)
        return None

    # -- stored data
    def _prisma(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        found = self.defined("prisma").get(name, ())
        here = [r for r in found if r[0] == path] or [r for r in found if posixpath.dirname(r[0]) == posixpath.dirname(path)]
        if len(here) == 1:
            self.row("references", src, path, here[0], line, 1.0 if here[0][0] == path else 0.95, "type of a field", name)

    def _sql(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        name, _, columns = name.partition(" ")
        kinds = {"function"} if sort == "sql-function" else {"table", "view"}
        found = [r for r in self.defined("sql").get(name.lower(), ()) if self.k.files[r[0]].symbols[r[1]].kind in kinds]
        here = [r for r in found if r[0] == path]
        if here:
            hit, conf, how = here[0], 1.0, "same file"
        elif near := self.nearest(path, found):
            hit = near[0]
            conf, how = (0.95, "only definition, in the same folder") if near[1] and posixpath.dirname(hit[0]) == posixpath.dirname(path) else (0.85, "only definition with this name" if near[1] else "nearest definition")
        else:
            return
        if sort == "sql-key":
            ours, _, theirs = columns.partition(" ")
            self.row("references", src, path, hit, line, conf, how, f"{ours} → {name}{'.' + theirs if theirs else ''}")
        elif sort in ("sql-on", "sql-function"):
            self.row("references", src, path, hit, line, conf, how, "runs" if sort == "sql-function" else "on")
        elif src or (path, hit, sort) not in self.seen:  # a file with sample data names a table once per row
            self.seen.add((path, hit, sort))
            self.row("queries", src, path, hit, line, min(conf, 0.85) if "text" in sort else conf, how, "writes" if sort.endswith("write") else "reads")

    # -- documents
    def _headings(self, path: str) -> dict[str, int]:
        if path not in self.slugs:
            out: dict[str, int] = {}
            times: dict[str, int] = {}
            for i, s in enumerate(self.k.files[path].symbols):
                if s.kind == "heading":
                    slug = _slug(s.name)
                    n = times[slug] = times.get(slug, -1) + 1
                    out.setdefault(f"{slug}-{n}" if n else slug, i)
            self.slugs[path] = out
        return self.slugs[path]

    def _link(self, path: str, src: SymRef | None, sort: str, name: str, line: int, w: dict) -> None:
        from urllib.parse import unquote
        file, _, part = name.partition("#")
        file, home, conf, how = unquote(file.split("?")[0]), path, 1.0, "link to this file"
        if file:
            k, base = self.k, posixpath.normpath(file.lstrip("/") if file.startswith("/") else posixpath.join(posixpath.dirname(path), file))
            home = base if base in k.paths else None
            if home is None:
                found = [p for p in (f"{base}.md", f"{base}.mdx", f"{base}/README.md", f"{base}/index.md") if p in k.paths]
                if len(found) != 1:
                    return
                home, conf, how = found[0], 0.85, "link without the ending of the file"
        if part and self.k.files[home].language == "markdown":
            idx = self._headings(home).get(unquote(part).lower())
            if idx is not None:
                return self.row("references", src, path, (home, idx), line, conf, "link to this heading", name)
        return self.row("references", src, path, home, line, conf, how, name)


def _shared(a: list[str], b: list[str]) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def _slug(heading: str) -> str:
    """The address of a heading as GitHub makes it."""
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", plain.strip().lower()).replace(" ", "-")

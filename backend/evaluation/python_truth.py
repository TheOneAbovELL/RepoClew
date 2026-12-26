"""Ground truth for Python repositories, computed with the standard library only: ``ast`` for structure and ``symtable`` for scoping.

Nothing here uses RepoWeave, and no repository code is imported or run. The resolver
answers only when the language rules settle the target: names bound in a scope or by an
import, ``module.name``, ``self.method`` and ``super().method`` through known bases.
Everything else is reported as undecided and is never held for or against RepoWeave.
"""

from __future__ import annotations

import ast
import builtins
import posixpath
import symtable
from dataclasses import dataclass, field

BUILTINS = set(dir(builtins))
Target = tuple[str, str, int]  # path, name, definition line


@dataclass
class Module:
    path: str
    tree: ast.Module
    table: symtable.SymbolTable
    defs: dict[str, ast.AST] = field(default_factory=dict)
    binds: dict[str, tuple] = field(default_factory=dict)  # name -> ("module", path) | ("name", path, name) | ("external",)
    stars: list[str] = field(default_factory=list)
    rebound: set[str] = field(default_factory=set)


@dataclass
class Truth:
    symbols: set[tuple] = field(default_factory=set)       # path, name, kind, line
    imports: set[tuple] = field(default_factory=set)       # path, target path
    calls: dict[tuple, set] = field(default_factory=dict)  # (path, line, name) -> targets, "external" or "undecided"
    inherits: dict[tuple, Target | str] = field(default_factory=dict)
    replaced: dict[tuple, set] = field(default_factory=dict)  # (path, line) of a method -> methods that override it
    decorators: set[tuple] = field(default_factory=set)     # the keys of calls that apply or make a decorator
    within: dict[tuple, int] = field(default_factory=dict)   # (path, line inside a decorator) -> the line that names it
    failed: list[str] = field(default_factory=list)


class Resolver:
    def __init__(self, files: dict[str, bytes], roots: list[str]):
        self.files, self.roots, self.mods, self.truth = set(files), roots, {}, Truth()
        for p, data in files.items():
            if not p.endswith(".py"):
                continue
            try:
                src = data.decode("utf-8-sig")
                self.mods[p] = Module(p, ast.parse(src), symtable.symtable(src, p, "exec"))
            except (SyntaxError, ValueError):
                self.truth.failed.append(p)
        for m in self.mods.values():
            self._bind(m)
        for m in self.mods.values():
            self._walk(m)
        for m in self.mods.values():
            self._overrides(m)

    def _overrides(self, m: Module) -> None:
        """A call through self may run a subclass's version. Record which methods replace which."""
        for node in [d for d in m.defs.values() if isinstance(d, ast.ClassDef)]:
            for s in node.body:
                if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef):
                    above = self.method((m.path, node), s.name, True)
                    while isinstance(above, tuple):
                        self.truth.replaced.setdefault(above[::2], set()).add((m.path, s.lineno))
                        holder = next((d for d in self.mods[above[0]].defs.values() if isinstance(d, ast.ClassDef) and any(b.lineno == above[2] for b in d.body)), None)
                        above = self.method((above[0], holder), s.name, True) if holder is not None else None

    def _find(self, dotted: str, base: str | None = None) -> str | None:
        for r in [base] if base is not None else self.roots:
            stem = posixpath.join(r, *dotted.split(".")) if dotted else r
            for c in (f"{stem}/__init__.py", f"{stem}.py"):
                if c.lstrip("/") in self.files:
                    return c.lstrip("/")
        return None

    def _locate(self, m: Module, node: ast.ImportFrom) -> str | None:
        if not node.level:
            return self._find(node.module or "")
        base = posixpath.dirname(m.path)
        for _ in range(node.level - 1):
            base = posixpath.dirname(base)
        return self._find(node.module or "", base)

    def _bind(self, m: Module) -> None:
        def stmts(body):  # module level only, looking inside if/try/with
            for s in body:
                yield s
                if isinstance(s, ast.If | ast.Try | ast.With | ast.For | ast.While):
                    for part in ("body", "orelse", "finalbody"):
                        yield from stmts(getattr(s, part, []))
                    for h in getattr(s, "handlers", []):
                        yield from stmts(h.body)

        seen: set[str] = set()
        for s in stmts(m.tree.body):
            names: list[str] = []
            if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                m.defs[s.name], names = s, [s.name]
            elif isinstance(s, ast.Import | ast.ImportFrom):
                names = self._bind_import(m, s, m.binds)
            elif isinstance(s, ast.Assign | ast.AnnAssign | ast.AugAssign):
                for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                    names += [n.id for n in ast.walk(t) if isinstance(n, ast.Name)]
            m.rebound |= {n for n in names if n in seen}
            seen |= set(names)
        # every import statement in the file counts as a dependency, wherever it stands
        for node in ast.walk(m.tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                scratch: dict = {}
                self._bind_import(m, node, scratch, record=True)

    def _bind_import(self, m: Module, s: ast.AST, into: dict, record: bool = False) -> list[str]:
        out = []
        if isinstance(s, ast.Import):
            for a in s.names:
                hit = self._find(a.name)
                if record and hit and hit != m.path:
                    self.truth.imports.add((m.path, hit))
                if a.asname:
                    into[a.asname] = ("module", hit) if hit else ("external",)
                else:
                    head = a.name.split(".")[0]
                    top = self._find(head)
                    into[head] = ("module", top) if top else ("external",)
                out.append(a.asname or a.name.split(".")[0])
            return out
        home = self._locate(m, s)
        for a in s.names:
            if a.name == "*":
                if home:
                    m.stars.append(home)
                    if record:
                        self.truth.imports.add((m.path, home))
                continue
            sub = None
            if home and home.endswith("__init__.py"):
                sub = self._find(a.name, posixpath.dirname(home))
            owns = home in self.mods and self._owns(home, a.name)
            if sub and not owns:
                into[a.asname or a.name] = ("module", sub)
                target = sub
            else:
                into[a.asname or a.name] = ("name", home, a.name) if home else ("external",)
                target = home
            if record and target and target != m.path:
                self.truth.imports.add((m.path, target))
            out.append(a.asname or a.name)
        return out

    def _owns(self, path: str, name: str) -> bool:
        for s in self.mods[path].tree.body:
            if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and s.name == name:
                return True
            if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in s.targets):
                return True
        return False

    def export(self, path: str | None, name: str, depth: int = 0):
        """A module's public name, followed through re-exports: node target, ("module", path), "external" or "undecided"."""
        m = self.mods.get(path or "")
        if m is None or depth > 6:
            return "undecided"
        if name in m.rebound:
            return "undecided"
        if name in m.defs:
            return self._target(m.path, m.defs[name])
        if name in m.binds:
            b = m.binds[name]
            return "external" if b[0] == "external" else b if b[0] == "module" else self.export(b[1], b[2], depth + 1)
        return "undecided"

    @staticmethod
    def _target(path: str, node: ast.AST) -> Target:
        return path, node.name, node.lineno

    def _class(self, path: str, expr: ast.expr):
        """The class a base expression names, or "external"/"undecided"."""
        if isinstance(expr, ast.Subscript):
            expr = expr.value
        if isinstance(expr, ast.Name):
            m = self.mods[path]
            hit = self.export(path, expr.id)
            return "external" if hit == "undecided" and expr.id in BUILTINS and expr.id not in m.defs else hit
        if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
            b = self.export(path, expr.value.id)
            if isinstance(b, tuple) and b[0] == "module":
                return self.export(b[1], expr.attr)
            return b if isinstance(b, str) else "undecided"
        return "undecided"

    def _node(self, t: Target) -> ast.ClassDef | None:
        n = self.mods[t[0]].defs.get(t[1])
        return n if isinstance(n, ast.ClassDef) and n.lineno == t[2] else None

    def method(self, cls: tuple[str, ast.ClassDef], name: str, skip_self: bool = False, depth: int = 0):
        """Look a method up along the bases, left to right. Any unknown base before the hit makes it undecided."""
        path, node = cls
        if not skip_self:
            own = [s for s in node.body if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef) and s.name == name]
            if own:
                return "undecided" if len(own) > 1 else self._target(path, own[0])
            for s in node.body:
                if isinstance(s, ast.Assign | ast.AnnAssign) and any(isinstance(n, ast.Name) and n.id == name for t in (s.targets if isinstance(s, ast.Assign) else [s.target]) for n in ast.walk(t)):
                    return "undecided"
        if depth > 8:
            return "undecided"
        for b in node.bases:
            hit = self._class(path, b)
            if isinstance(hit, tuple) and len(hit) == 3 and (bn := self._node(hit)):
                found = self.method((hit[0], bn), name, False, depth + 1)
                if found != "missing":
                    return found
            elif not (isinstance(b, ast.Name) and b.id == "object"):
                return "undecided"
        return "missing"

    def _walk(self, m: Module) -> None:
        t = self.truth

        def scope_defs(fn: ast.AST) -> dict[str, list]:
            """Names bound directly in a function: nested definitions, imports, parameters and assignments."""
            out: dict[str, list] = {}
            a = fn.args
            for p in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, [a.vararg, a.kwarg])]:
                out.setdefault(p.arg, []).append("param")

            def visit(n: ast.AST) -> None:
                for c in ast.iter_child_nodes(n):
                    if isinstance(c, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                        out.setdefault(c.name, []).append(c)
                        continue
                    if isinstance(c, ast.Lambda):
                        continue
                    if isinstance(c, ast.Import | ast.ImportFrom):
                        b: dict = {}
                        self._bind_import(m, c, b)
                        for k, v in b.items():
                            out.setdefault(k, []).append(v)
                    elif isinstance(c, ast.Name) and isinstance(c.ctx, ast.Store):
                        out.setdefault(c.id, []).append("var")
                    elif isinstance(c, ast.Global | ast.Nonlocal):
                        for g in c.names:
                            out.setdefault(g, []).append("var")
                    visit(c)

            if not isinstance(fn, ast.Lambda):
                for s in fn.body:
                    holder = ast.Module([s], [])
                    visit(holder)
            return out

        def name_target(name: str, scopes: list[dict]):
            for sc in reversed(scopes):
                if name in sc:
                    b = sc[name]
                    if len(b) != 1 or isinstance(b[0], str):
                        return "undecided"
                    if isinstance(b[0], ast.AST):
                        return self._target(m.path, b[0])
                    return "external" if b[0][0] == "external" else b[0] if b[0][0] == "module" else self.export(b[0][1], b[0][2])
            if name in m.defs or name in m.binds:
                return self.export(m.path, name)
            if m.stars or name in m.rebound:
                return "undecided"
            return "external" if name in BUILTINS and name not in {s.get_name() for s in m.table.get_symbols() if s.is_assigned()} else "undecided"

        def resolve(call: ast.Call, scopes: list[dict], cls: ast.ClassDef | None, first: str | None):
            f = call.func
            if isinstance(f, ast.Name):
                return f.id, name_target(f.id, scopes)
            if not isinstance(f, ast.Attribute):
                return "", "undecided"
            v = f.value
            if isinstance(v, ast.Name) and cls is not None and v.id == first:
                hit = self.method((m.path, cls), f.attr)
                return f.attr, "undecided" if hit == "missing" else hit
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "super" and not v.args and cls is not None:
                hit = self.method((m.path, cls), f.attr, True)
                return f.attr, "undecided" if hit == "missing" else hit
            if isinstance(v, ast.Name):
                b = name_target(v.id, scopes)
                if b == "external":
                    return f.attr, "external"
                if isinstance(b, tuple) and b[0] == "module":
                    return f.attr, self.export(b[1], f.attr)
                if isinstance(b, tuple) and len(b) == 3 and (cn := self._node(b)):
                    hit = self.method((b[0], cn), f.attr)
                    return f.attr, "undecided" if hit == "missing" else hit
            return f.attr, "undecided"

        def decorators(c: ast.AST, scopes: list[dict], cls: ast.ClassDef | None, first: str | None) -> None:
            """"@name" calls name with the function. With arguments, "@name(...)", the call is already in the tree."""
            for d in c.decorator_list:
                f = d.func if isinstance(d, ast.Call) else d
                t.decorators.add((m.path, f.end_lineno or f.lineno, f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")))
                t.within |= {(m.path, n): f.end_lineno or f.lineno for n in range(d.lineno, (d.end_lineno or d.lineno) + 1)}
                if isinstance(d, ast.Name | ast.Attribute):
                    name, hit = resolve(ast.Call(d, [], []), scopes, cls, first)
                    if isinstance(hit, tuple) and hit[0] == "module":
                        hit = "undecided"
                    t.calls.setdefault((m.path, d.end_lineno or d.lineno, name), set()).add(hit)

        def visit(n: ast.AST, scopes: list[dict], cls: ast.ClassDef | None, first: str | None, inside_class: bool) -> None:
            for c in ast.iter_child_nodes(n):
                if isinstance(c, ast.FunctionDef | ast.AsyncFunctionDef):
                    t.symbols.add((m.path, c.name, "function", c.lineno))
                    decorators(c, scopes, cls, first)
                    for d in [*c.decorator_list, *c.args.defaults, *filter(None, c.args.kw_defaults)]:
                        visit(ast.Module([ast.Expr(d)], []), scopes, cls, first, inside_class)
                    static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in c.decorator_list)
                    args = [*c.args.posonlyargs, *c.args.args]
                    own = args[0].arg if inside_class and args and not static else (first if not inside_class else None)
                    body = ast.Module(c.body, [])
                    visit(body, [*scopes, scope_defs(c)], cls, own, False)
                elif isinstance(c, ast.ClassDef):
                    t.symbols.add((m.path, c.name, "class", c.lineno))
                    decorators(c, scopes, cls, first)
                    for b in c.bases:
                        if not scopes and c is m.defs.get(c.name):
                            nm = ast.unparse(b.value if isinstance(b, ast.Subscript) else b).split(".")[-1]
                            t.inherits[(m.path, c.name, nm)] = self._class(m.path, b)
                    for d in c.decorator_list:
                        visit(ast.Module([ast.Expr(d)], []), scopes, cls, first, inside_class)
                    visit(ast.Module(c.body, []), scopes, c if m.defs.get(c.name) is c else None, None, True)
                elif isinstance(c, ast.Lambda):
                    visit(ast.Module([ast.Expr(c.body)], []), [*scopes, scope_defs(c)], cls, first, False)
                else:
                    if isinstance(c, ast.Call):
                        name, hit = resolve(c, scopes, cls, first)
                        if name:
                            if isinstance(hit, tuple) and hit[0] == "module":
                                hit = "undecided"
                            t.calls.setdefault((m.path, (c.func.end_lineno or c.lineno), name), set()).add(hit)
                    visit(c, scopes, cls, first, inside_class)

        visit(m.tree, [], None, None, False)

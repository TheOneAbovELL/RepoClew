"""Every priority language: detection, parsing, symbols, cross-file relationships and explanation."""

from __future__ import annotations

import pytest
from conftest import FIXTURES, folder

from repoclew.intel.explain import explain_selection
from repoclew.intel.languages import BY_ID, CAPABILITIES, LANGUAGES, detect
from repoclew.intel.linking import link
from repoclew.intel.model import ParsedFile
from repoclew.intel.parsing import parse_source, parse_tree


def load(name: str) -> dict[str, tuple[ParsedFile, bytes]]:
    out = {}
    for path, data in folder(FIXTURES / name).items():
        lang = detect(path, data)
        out[path] = (parse_source(lang.id if lang else None, data), data)
    return out


# language -> (file, caller, callee, callee file, class, base)
CODE = {
    "python": ("main.py", "area", "scale", "shapes.py", "Square", "Shape"),
    "javascript": ("main.js", "area", "scale", "shapes.js", "Square", "Shape"),
    "typescript": ("main.ts", "area", "scale", "shapes.ts", "Square", "Shape"),
    "java": ("com/acme/app/Square.java", "area", "scale", "com/acme/Shape.java", "Square", "Shape"),
    "go": ("main.go", "Area", "Scale", "geometry/shape.go", None, None),
    "php": ("src/Square.php", "area", "scale", "src/Shape.php", "Square", "Shape"),
    "ruby": ("main.rb", "area", "scale", "shape.rb", "Square", "Shape"),
    "csharp": ("Program.cs", "Area", "Scale", "Shape.cs", "Square", "Shape"),
    "c": ("main.c", "main", "total_area", "main.c", None, None),
    "cpp": ("main.cpp", "area", "scale", "shape.hpp", "Square", "Shape"),
    "rust": ("src/main.rs", "area", "scale", "src/shape.rs", "Square", "Shape"),
    "kotlin": ("com/acme/app/Main.kt", "area", "scale", "com/acme/Shape.kt", "Square", "Shape"),
    "swift": ("Sources/main.swift", "area", "scale", "Sources/Shape.swift", "Square", "Shape"),
    "dart": ("main.dart", "area", "scale", "shape.dart", "Square", "Shape"),
    "r": ("main.R", "total_area", "scale_value", "shape.R", None, None),
    "scala": ("com/acme/app/Main.scala", "area", "scale", "com/acme/Shape.scala", "Square", "Shape"),
    "bash": ("main.sh", "total_area", "scale", "lib.sh", None, None),
    "powershell": ("Main.ps1", "Get-TotalArea", "Get-Scaled", "Shape.ps1", None, None),
    "lua": ("main.lua", "total_area", "scale", "shape.lua", None, None),
    "elixir": ("lib/main.ex", "area", "scale", "lib/shape.ex", None, None),
    "solidity": ("Square.sol", "area", "scale", "Shape.sol", "Square", "Shape"),
}


@pytest.mark.parametrize("lang", CODE)
def test_code_language_links_across_files(lang):
    path, caller, callee, callee_file, cls, base = CODE[lang]
    files = load(lang)
    pf = files[path][0]
    assert pf.language == lang and pf.parsed and not pf.has_errors
    cfg = {p: d.decode() for p, (_, d) in files.items() if p.endswith("go.mod")}
    parsed = {p: f for p, (f, _) in files.items()}
    linked = link(parsed, cfg)
    name = lambda ref: parsed[ref[0]].symbols[ref[1]].name if ref else None  # noqa: E731
    calls = [e for e in linked.edges if e.kind == "calls" and name(e.src_symbol) == caller and name(e.dst_symbol) == callee and e.src_file == path]
    assert calls and calls[0].dst_file == callee_file and calls[0].confidence >= 0.95
    if callee_file != path and lang != "swift":
        assert any(e.kind == "imports" and e.src_file == path for e in linked.edges)
    if cls:
        inherits = [e for e in linked.edges if e.kind in ("inherits", "implements") and name(e.src_symbol) == cls]
        assert inherits and name(inherits[0].dst_symbol) == base
    for e in linked.edges:
        assert 0 < e.confidence <= 1 and e.provenance


TOTAL = {"python": "main.py", "javascript": "main.js", "java": "com/acme/app/Square.java", "go": "main.go", "php": "src/Square.php", "ruby": "main.rb", "csharp": "Program.cs", "cpp": "main.cpp", "c": "main.c", "rust": "src/main.rs",
         "kotlin": "com/acme/app/Main.kt", "swift": "Sources/main.swift", "dart": "main.dart", "scala": "com/acme/app/Main.scala", "lua": "main.lua", "r": "main.R", "bash": "main.sh", "powershell": "Main.ps1"}


@pytest.mark.parametrize("lang", TOTAL)
def test_loop_explained_in_every_language(lang):
    """The same summing function, in each language, must be described as a loop that builds a total."""
    pf, data = load(lang)[TOTAL[lang]]
    fn = next(s for s in pf.symbols if s.name.lower().replace("_", "").replace("-", "").endswith("totalarea"))
    ex = explain_selection(lang, data, fn.start_line, fn.end_line, "beginner")
    text = " ".join(r["text"] for r in ex["lines"])
    assert "one at a time" in text or "Count with a loop" in text
    assert "total" in text and "loop" in {c["id"] for c in ex["concepts"]}
    assert "without handing back a value" not in ex["simple"]
    covered = {n for r in ex["lines"] for n in range(r["start"], r["end"] + 1)}
    assert fn.start_line in covered and all(fn.start_line <= n <= fn.end_line for n in covered)


@pytest.mark.parametrize("lang,path", [("jsx", "App.jsx"), ("tsx", "App.tsx")])
def test_components_render_components(lang, path):
    files = load(lang)
    linked = link({p: f for p, (f, _) in files.items()})
    assert files[path][0].language == lang
    assert [(e.src_file, e.dst_file) for e in linked.edges if e.kind == "renders"] == [(path, path.replace("App", "Badge"))]


CONFIG = {"package.json": ("json", "scripts"), "compose.yaml": ("yaml", "services"), "settings.toml": ("toml", "server"), "Dockerfile": ("dockerfile", "build"), "main.tf": ("terraform", "resource.aws_s3_bucket.assets"),
          "job.hcl": ("hcl", "job.api"), "schema.graphql": ("graphql", "Shape"), "shape.proto": ("proto", "ShapeService"), "schema.prisma": ("prisma", "User"), "README.md": ("markdown", "Usage"), ".env.example": ("env", "API_KEY"), "pom.xml": ("xml", None)}


@pytest.mark.parametrize("path", CONFIG)
def test_configuration_formats(path):
    lang, symbol = CONFIG[path]
    pf, data = load("config")[path]
    assert pf.language == lang and not pf.has_errors
    if symbol:
        assert symbol in {s.name for s in pf.symbols}
    assert explain_selection(lang, data, 1, 2, "beginner")["simple"]


def test_sql_tables_and_keys():
    files = {p: f for p, (f, _) in load("sql").items()}
    syms = files["schema.sql"].symbols
    assert [(s.name, s.kind) for s in syms] == [("customers", "table"), ("orders", "table"), ("big_orders", "view")]
    assert [f["name"] for f in syms[1].meta["fields"]] == ["id", "customer_id", "total"]
    rel = [e for e in link(files).edges if e.kind == "relates"]
    assert [(e.src_symbol[1], e.dst_symbol[1]) for e in rel] == [(1, 0)]


def test_web_page_assets():
    files = {p: f for p, (f, _) in load("html").items()}
    got = {(e.src_file, e.dst_file) for e in link(files).edges}
    assert got == {("index.html", "style.css"), ("index.html", "main.js"), ("style.css", "base.css")}


def test_registry_is_complete_and_honest():
    assert len({x.id for x in LANGUAGES}) == len(LANGUAGES)
    for x in LANGUAGES:
        assert set(x.capabilities) == set(CAPABILITIES)
        if x.grammar is None:
            assert x.capabilities["ast"] in ("none", "na")
        # No type checker is run, so cross-file resolution must never be advertised as complete.
        assert x.capabilities["definitions"] != "full" and x.capabilities["calls"] != "full"


SMALL = {"vue": b"<template>\n  <p>{{ a }}</p>\n</template>\n<script>\nexport default {}\n</script>\n", "svelte": b"<script>\n  let a = 1;\n</script>\n<p>{a}</p>\n",
         "astro": b"---\nconst a = 1;\n---\n<p>{a}</p>\n"}


def test_every_claim_of_the_registry_has_a_test():
    """A new claim fails here until the tables of this file, or of the framework tests, cover it."""
    config = {lang for lang, _ in CONFIG.values()}
    components = {"vue", "svelte", "scss", "astro"}  # test_components.py, test_framework_support.py
    linked = {"terraform", "hcl", "graphql", "proto", "dockerfile", "yaml", "json", "xml", "css", "html", "prisma", "markdown", "ini", "sql"}  # test_config_links.py
    more = {"kotlin", "swift", "dart", "scala", "rust", "cpp", "r", "lua"}  # test_frameworks_more.py
    frameworks = {"javascript", "jsx", "typescript", "tsx", "python", "java", "go", "php", "ruby", "csharp", "sql", "prisma"} | more | {"vue", "svelte", "yaml", "astro", "elixir"}  # test_framework_support.py, test_frameworks.py, test_components.py, test_workflow_jobs_and_local_actions
    shown = {"jsx", "tsx", "html", "css"}
    tree = set(CODE) | config | shown | {"sql"} | components
    proof = {"ast": tree, "syntax": tree, "symbols": tree | {"xml", "ini", "env"}, "definitions": set(CODE) | shown | components | linked, "calls": set(CODE) | shown | components,
             "references": set(CODE) | shown | components | linked, "dependencies": set(CODE) | shown | components | {"proto", "terraform", "yaml", "json", "xml", "markdown"}, "frameworks": frameworks}
    for x in LANGUAGES:
        for name, level in x.capabilities.items():
            assert level in ("none", "na") or name in ("identification", "explanations") or x.id in proof[name], f"{x.id} claims {level} {name} without a test"
        if x.capabilities["explanations"] == "full":
            assert x.id in set(TOTAL) | {"jsx", "typescript", "tsx"}


@pytest.mark.parametrize("lang", SMALL)
def test_component_files_have_a_syntax_tree(lang):
    assert not parse_tree(lang, SMALL[lang]).root_node.has_error and explain_selection(lang, SMALL[lang], 1, 3)["simple"]


def test_protocol_files_import_each_other():
    files = {"a.proto": 'syntax = "proto3";\nimport "b.proto";\nmessage A {}\n', "b.proto": 'syntax = "proto3";\nmessage B {}\n'}
    linked = link({p: parse_source("proto", s.encode()) for p, s in files.items()})
    assert ("imports", "a.proto", "b.proto") in {(e.kind, e.src_file, e.dst_file) for e in linked.edges}


def test_every_extension_and_file_name_is_detected():
    for x in LANGUAGES:
        for name in [*(f"dir/file{e}" for e in x.extensions), *(f"dir/{f}" for f in x.filenames)]:
            assert detect(name, b"").id == x.id, name


@pytest.mark.parametrize("path,head,expected", [("page.html.erb", b"<p>", "html"), ("mail.blade.php", b"@if", "html"), ("a.ejs", b"<p>", "html"), ("values.yaml.j2", b"a: 1", "yaml"), ("shop.gemspec", b"", "ruby"), ("config.ru", b"", "ruby"),
                          ("SConstruct", b"", "python"), ("de.ts", b"<?xml version='1.0'?><!DOCTYPE TS>", "xml"), ("Foo.h", b"#import <UIKit/UIKit.h>\n@interface Foo\n", None),("a/b.py", b"", "python"), ("run", b"#!/usr/bin/env python3\n", "python"), ("x", b"#!/bin/bash\n", "bash"), ("a.h", b"class Foo {\npublic:\n", "cpp"), ("a.h", b"int x;", "c"), ("Dockerfile.dev", b"", "dockerfile"), ("x.unknown", b"", None), ("noext", b"text", None)])
def test_detection(path, head, expected):
    got = detect(path, head)
    assert (got.id if got else None) == expected


@pytest.mark.parametrize("lang", [x.id for x in LANGUAGES if x.grammar])
def test_broken_input_never_raises(lang):
    for junk in (b"", b"\xff\xfe\x00\x01", b"}}}}((((", b"def f(:\n  for if\n", b"a" * 5000, "é漢字🙂\n".encode() * 20):
        pf = parse_source(lang, junk)
        assert not pf.note.startswith("Parser failed"), pf.note
        for level in ("beginner", "advanced"):
            assert explain_selection(lang, junk, 1, 3, level)["simple"]


def test_round_trip_of_cached_results():
    pf = parse_source("python", (FIXTURES / "python" / "main.py").read_bytes())
    assert ParsedFile.from_dict(pf.to_dict()) == pf


def test_deeply_nested_input_is_survivable():
    src = ("(" * 4000 + "1" + ")" * 4000).encode()
    assert parse_source("python", b"x = " + src) is not None


def test_registered_ids_match():
    assert BY_ID["tsx"].grammar == "tsx"


def test_grouped_php_imports_keep_their_namespace():
    refs = parse_source("php", b"<?php\nuse Acme\\Shared\\{Money, Text\\Line as L};\nuse Plain\\One;\n").imports
    assert [(r.module, r.aliases) for r in refs] == [("Acme\\Shared\\Money", {"Money": "Money"}), ("Acme\\Shared\\Text\\Line", {"L": "Line"}), ("Plain\\One", {"One": "One"})]

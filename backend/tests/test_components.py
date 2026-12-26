"""Vue, Svelte and style files: what is read, what is linked, and what must not be."""

from __future__ import annotations

import time

import pytest

from codescope.intel import components, styles
from codescope.intel.explain import explain_selection
from codescope.intel.flow import control_flow
from codescope.intel.linking import link
from codescope.intel.model import ParsedFile
from codescope.intel.parsing import parse_source

API = "export function store(n: number) { return n }\nexport function stop() {}\n"
PAGE = """<!-- <script> not this one </script> -->
<template>
  <Child v-for="(pet, i) in list(pets)" :key="pet.id" @click="save(pet)" @close="stop" />
  <pet-card v-if="a > b" @x="(money) => { money(1) }" title="save(1)" />
  <p>{{ label(2) }} {{ pet(2) }} {{ 'money(1)' }}</p>
</template>
<script setup lang="ts" generic="T extends Foo<X>">
import { store, stop } from './b'
import Child from './Child.vue'
import PetCard from './cards/PetCard.vue'
function save(n: number) { return store(n) }
function label(p) { return p }
function money(n) { return n }
function pet() { return 1 }
const total = store(3)
</script>
<style lang="scss">.box { color: red }</style>
"""


def linked(files: dict[str, tuple[str, str]], configs: dict[str, str] | None = None):
    parsed = {p: parse_source(lang, text.encode()) for p, (lang, text) in files.items()}
    out = link(parsed, configs)
    name = lambda r: r and parsed[r[0]].symbols[r[1]].name  # noqa: E731
    return parsed, {(e.src_file, e.line, e.kind, name(e.src_symbol), name(e.dst_symbol) or e.dst_file) for e in out.edges}, out


@pytest.fixture(scope="module")
def vue():
    return linked({"src/Page.vue": ("vue", PAGE), "src/Child.vue": ("vue", "<template><i/></template>\n"), "src/cards/PetCard.vue": ("vue", "<template><p/></template>\n"),
                   "src/b.ts": ("typescript", API), "src/main.ts": ("typescript", "import Page from './Page.vue'\nmount(Page)\n")})


def test_a_component_is_named_after_its_file_and_covers_all_of_it(vue):
    page = vue[0]["src/Page.vue"]
    assert [(s.name, s.kind, s.start_line, s.end_line) for s in page.symbols if "component" in s.meta] == [("Page", "function", 1, 17)]
    assert next(s for s in page.symbols if s.name == "save").start_line == 11  # the line in the file, not in the script


def test_a_template_shows_components_and_calls_functions(vue):
    rows = {r for r in vue[1] if r[0] == "src/Page.vue"}
    assert {("src/Page.vue", 3, "renders", "Page", "Child"), ("src/Page.vue", 4, "renders", "Page", "PetCard"), ("src/Page.vue", 3, "calls", "Page", "save"),
            ("src/Page.vue", 3, "calls", "Page", "stop"), ("src/Page.vue", 5, "calls", "Page", "label"), ("src/Page.vue", 11, "calls", "save", "store")} <= rows
    assert any(r[0] == "src/main.ts" and r[4] == "Page" for r in vue[1])


def test_names_that_the_template_binds_itself_and_text_in_quotes_are_no_calls(vue):
    assert not {r[4] for r in vue[1] if r[3] == "Page"} & {"pet", "money"}


def test_the_options_of_a_component_are_its_members():
    text = "<template><button @click=\"save\">x</button></template>\n<script>\nexport default {\n  computed: { full() { return this.save() } },\n  methods: { save() { return 1 } },\n}\n</script>\n"
    parsed, rows, _ = linked({"Pets.vue": ("vue", text)})
    assert {("Pets.vue", 1, "calls", "Pets", "save"), ("Pets.vue", 4, "calls", "full", "save")} <= rows
    assert next(s for s in parsed["Pets.vue"].symbols if s.name == "Pets").kind == "class"


def test_svelte_blocks_events_and_the_lib_alias():
    text = ("<script lang=\"ts\">\n  import { store } from '$lib/b'\n  import Row from '$lib/Row.svelte'\n  let { items } = $props()\n  function save(n: number) { return n }\n  function item() {}\n</script>\n"
            "{#each items as item (item.id)}\n  <Row onclick={() => save(1)} {...items} />\n  {item.name} {item()}\n{:else if store(5)}\n{/each}\n")
    _, rows, out = linked({"src/routes/pets/[id]/+page.svelte": ("svelte", text), "src/lib/Row.svelte": ("svelte", "<p>x</p>\n"), "src/lib/b.ts": ("typescript", API),
                           "src/routes/(app)/api/+server.ts": ("typescript", "export function GET() { return 1 }\nfunction POST() {}\n")})
    here = {r[2:3] + r[4:] for r in rows if r[0].endswith("+page.svelte")}
    assert {("renders", "Row"), ("calls", "save"), ("calls", "store"), ("imports", "src/lib/Row.svelte")} <= here and ("calls", "item") not in here
    assert {(e.method, e.path) for e in out.endpoints} == {("GET", "/pets/{id}"), ("GET", "/api")}


def test_nuxt_pages_have_addresses_only_in_a_nuxt_project():
    files = {"pages/pets/[id].vue": ("vue", "<template><p/></template>\n")}
    assert linked(files)[2].endpoints == []
    assert [(e.method, e.path) for e in linked(files | {"nuxt.config.ts": ("typescript", "export default {}\n")})[2].endpoints] == [("GET", "/pets/{id}")]


@pytest.mark.parametrize("language", components.LANGUAGES)
def test_every_byte_keeps_its_place(language):
    source = "<p>é</p>\r\n<script>\r\nlet é = 1\r\n</script>\r\n<style>a{}</style>\r\n".encode()
    inner, text = components.unwrap(language, source)
    assert inner == "javascript" and len(text) == len(source) and text.count(b"\r\n") == source.count(b"\r\n") and text.index("let é".encode()) == source.index("let é".encode())


def test_flow_and_explanations_read_the_part_that_is_selected():
    text = PAGE.replace("return store(n) }", "if (n > 1) { return 2 }\n  return store(n)\n}").encode()
    assert control_flow(*components.unwrap("vue", text), 11)["complexity"] == 2
    whole = explain_selection("vue", text, 1, text.count(b"\n"))
    assert whole["title"] == "Vue component" and "the template" in whole["simple"] and "the script" in whole["simple"] and "the styles" in whole["simple"]
    shown = " ".join(r["text"] for r in explain_selection("vue", text, 3, 3)["lines"])
    assert "The component `Child`" in shown and "repeated once for each" in shown
    assert "Bring in `stop` and `store`" in explain_selection("vue", text, 8, 8)["simple"]
    assert "each entry of `items`" in str(explain_selection("svelte", b"{#each items as item (item.id)}\n<p>{item}</p>\n{/each}\n", 1, 3))


def test_a_file_made_to_be_slow_is_not():
    for text in ("<a {" * 50_000, "<script \"" * 50_000, "<!--" * 50_000, "{{" * 100_000, "<a b=\"" * 50_000, "<p>{((((" * 40_000, "<a @x=\"" + "a." * 40_000 + "\">"):
        for language in components.LANGUAGES:
            began = time.perf_counter()
            parse_source(language, text.encode())
            assert time.perf_counter() - began < 4, (language, text[:12])


# ---- styles --------------------------------------------------------------------------------------
def test_scss_names_are_linked_through_use_forward_and_partials():
    main = ("@use 'b' as b;\n@use 'sub/c';\n$main: red !default; // $dark\n@mixin card($x: 1) { color: $x; }\n.box {\n  @include card($main);\n  color: b.$dark;\n  width: b.half(2px);\n"
            "  @include c.wide { top: 0 }\n  @extend %p;\n  height: calc(#{$main} + var(--x));\n}\n%p { top: 0 }\n.y { color: $dark; }\n")
    parsed, rows, _ = linked({"a.scss": ("scss", main), "_b.scss": ("scss", "$dark: black;\n@function half($n) { @return $n / 2; }\n"), "sub/_c.scss": ("scss", "@mixin wide { @content; }\n"),
                              "other.scss": ("scss", "$dark: white;\n")})
    here = {r[1:] for r in rows if r[0] == "a.scss"}
    assert {(1, "imports", None, "_b.scss"), (2, "imports", None, "sub/_c.scss"), (6, "calls", ".box", "card"), (6, "references", ".box", "$main"), (7, "references", ".box", "$dark"), (8, "calls", ".box", "half"),
            (9, "calls", ".box", "wide"), (10, "references", ".box", "%p")} <= here
    assert not any(r[0] in (4, 14) and r[3] in ("$x", "$dark") for r in here)  # a parameter; and a name that needs its name space
    assert not parsed["a.scss"].has_errors


def test_less_and_indented_sass_are_read_too():
    _, less, _ = linked({"a.less": ("scss", "@import (reference) 'b';\n@main: red;\n.card(@x; @y: 2) when (@x > 1) { color: @x; }\n.box {\n  .card(@main);\n  .clear;\n  color: @dark;\n}\n"), "b.less": ("scss", "@dark: black;\n.clear() { clear: both }\n")})
    assert {(5, "calls", ".box", ".card"), (5, "references", ".box", "@main"), (6, "calls", ".box", ".clear"), (7, "references", ".box", "@dark")} <= {r[1:] for r in less}
    parsed, sass, _ = linked({"a.sass": ("scss", "@import 'b'\n=card($x)\n  color: $x\n.box\n  +card(1)\n  a\n    color: $dark\n.y\n  top: 0\n"), "_b.sass": ("scss", "$dark: black\n")})
    assert {(5, "calls", ".box", "card"), (7, "references", "a", "$dark")} <= {r[1:] for r in sass}
    assert [(s.name, s.start_line, s.end_line) for s in parsed["a.sass"].symbols if s.kind == "mixin"] == [("card", 2, 3)]


def test_hostile_styles_take_no_time():
    for text in ("(" * 200_000, "#{" * 100_000, "a{" * 60_000, "/*" * 100_000, "@mixin a(" * 30_000, "$a:" * 60_000, "\"" * 100_000, " " * 200_000, "@use 'a' as" * 20_000, ".a(" * 60_000):
        began = time.perf_counter()
        styles.finish(text.encode(), ParsedFile("scss"))
        assert time.perf_counter() - began < 4, text[:12]

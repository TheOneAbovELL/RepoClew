"""Control flow, data flow, summaries and change risk. The expected graphs were worked out by hand from the source next to them."""

from __future__ import annotations

import json
import re
import threading
import time

import pytest
from conftest import import_zip
from sqlalchemy import update

from codescope.intel import flow
from codescope.intel.flow import control_flow, data_flow
from codescope.intel.flow_facts import function_facts


def paths(language: str, source: str, line: int = 1) -> tuple[set[str], dict]:
    """Edges written as ``label -kind-> label``."""
    r = control_flow(language, source.encode(), line)
    assert r["supported"], r["reason"]
    label = {n["id"]: "start" if n["kind"] == "entry" else n["label"].rstrip(";") for n in r["nodes"]}
    assert all(e["source"] in label and e["target"] in label for e in r["edges"])
    return {f"{label[e['source']]} -{e['kind']}-> {label[e['target']]}" for e in r["edges"]}, r


def edges(text: str) -> set[str]:
    return {x.strip() for x in text.strip().splitlines()}


def links(language: str, source: str, name: str, line: int = 1) -> tuple[set[tuple], dict]:
    r = data_flow(language, source.encode(), line, name)
    assert r["supported"], r["reason"]
    return {(x["from"], x["to"], x["certainty"]) for x in r["links"]}, r


# ---- control flow -----------------------------------------------------------------
def test_python_branches_loops_and_early_exit():
    got, r = paths("python", """\
def f(xs):
    for x in xs:
        if x < 0:
            continue
        elif x > 9:
            break
        use(x)
    else:
        return 1
    while True:
        step()
""")
    assert got == edges("""
        start -next-> for x in xs
        for x in xs -true-> if x < 0
        if x < 0 -true-> continue
        continue -repeat-> for x in xs
        if x < 0 -false-> if x > 9
        if x > 9 -true-> break
        break -next-> while True
        if x > 9 -false-> use(x)
        use(x) -repeat-> for x in xs
        for x in xs -done-> return 1
        return 1 -return-> end
        while True -true-> step()
        step() -repeat-> while True""")
    assert r["complexity"] == 5 and [n["kind"] for n in r["nodes"]].count("loop") == 2


def test_python_errors_pass_through_finally():
    got, r = paths("python", """\
def f(a):
    try:
        x = load(a)
    except KeyError:
        return 0
    finally:
        close()
    return x
""")
    assert got == edges("""
        start -next-> x = load(a)
        x = load(a) -exception-> except KeyError
        x = load(a) -exception-> finally
        x = load(a) -next-> finally
        except KeyError -next-> return 0
        return 0 -return-> finally
        finally -next-> close()
        close() -exception-> end
        close() -return-> end
        close() -next-> return x
        return x -return-> end""")
    assert r["complexity"] == 2 and {n["kind"] for n in r["nodes"]} == {"entry", "step", "handler", "return", "exit"}


def test_a_raise_goes_to_the_handler_that_names_it():
    got, _ = paths("python", """\
def f(a):
    try:
        raise ValueError(a)
    except KeyError:
        one()
    except ValueError:
        two()
""")
    assert "raise ValueError(a) -exception-> except ValueError" in got
    assert not any("except KeyError" in e or "raise" in e and "-> end" in e for e in got)  # that handler is never reached


def test_waiting_is_a_step_and_match_reaches_each_case():
    got, r = paths("python", """\
async def f(q):
    m = await q.get()
    match m:
        case 1:
            a()
        case _:
            b()
""")
    assert got == edges("""
        start -next-> m = await q.get()
        m = await q.get() -next-> match m
        match m -true-> case 1
        case 1 -next-> a()
        match m -false-> case _
        case _ -next-> b()
        a() -next-> end
        b() -next-> end""")
    assert any("await" in n for n in r["notes"]) and r["complexity"] == 2


SWITCH = """
    start -next-> switch a
    switch a -true-> case 1
    switch a -true-> case 2
    switch a -false-> default
    case 1 -next-> one()
    one() -next-> two()
    case 2 -next-> two()
    two() -next-> {}
    {} -next-> end
    default -next-> three()
    three() -next-> end"""


@pytest.mark.parametrize("language,source,stop", [
    ("javascript", "function f(a) {\n switch (a) { case 1: one(); case 2: two(); break; default: three(); }\n}", "break"),
    ("typescript", "function f(a: number): void {\n switch (a) { case 1: one(); case 2: two(); break; default: three(); }\n}", "break"),
    ("java", "class A { void f(int a) {\n switch (a) { case 1: one(); case 2: two(); break; default: three(); }\n} }", "break"),
    ("c", "void f(int a) {\n switch (a) { case 1: one(); case 2: two(); break; default: three(); }\n}", "break"),
    ("cpp", "void f(int a) {\n switch (a) { case 1: one(); case 2: two(); break; default: three(); }\n}", "break"),
    ("php", "<?php function f($a) {\n switch ($a) { case 1: one(); case 2: two(); break; default: three(); }\n}", "break")])
def test_cases_fall_through_until_break(language, source, stop):
    got, r = paths(language, source, 2)
    assert {e.replace("$a", "a") for e in got} == edges(SWITCH.replace("{}", stop)) and r["complexity"] == 3


def test_go_switch_falls_through_only_when_asked():
    got, _ = paths("go", "package p\nfunc f(a int) {\n switch a {\n case 1:\n  one()\n  fallthrough\n case 2:\n  two()\n }\n}", 3)
    assert got == edges("""
        start -next-> switch a
        switch a -true-> case 1
        case 1 -next-> one()
        one() -next-> fallthrough
        fallthrough -next-> two()
        switch a -true-> case 2
        case 2 -next-> two()
        two() -next-> end
        switch a -false-> end""")


COUNTED = """
    start -next-> {init}
    {init} -next-> for i < 3
    for i < 3 -true-> if i == 1
    if i == 1 -true-> continue
    continue -repeat-> i++
    if i == 1 -false-> go()
    go() -next-> i++
    i++ -repeat-> for i < 3
    for i < 3 -done-> end"""


@pytest.mark.parametrize("language,source,init", [
    ("javascript", "function f() {\n for (let i = 0; i < 3; i++) { if (i == 1) continue; go(); }\n}", "let i = 0"),
    ("tsx", "function f() {\n for (let i = 0; i < 3; i++) { if (i == 1) continue; go(); }\n}", "let i = 0"),
    ("java", "class A { void f() {\n for (int i = 0; i < 3; i++) { if (i == 1) continue; go(); }\n} }", "int i = 0"),
    ("csharp", "class A { void F() {\n for (int i = 0; i < 3; i++) { if (i == 1) continue; go(); }\n} }", "int i = 0"),
    ("c", "void f() {\n for (int i = 0; i < 3; i++) { if (i == 1) continue; go(); }\n}", "int i = 0"),
    ("go", "package p\nfunc f() {\n for i := 0; i < 3; i++ { if i == 1 { continue }\n go() }\n}".replace("go()", "run()"), "i := 0")])
def test_counted_loops(language, source, init):
    got, r = paths(language, source, 3 if language == "go" else 2)
    want = COUNTED.replace("{init}", init).replace("go()", "run()" if language == "go" else "go()")
    assert got == edges(want) and r["complexity"] == 3


def test_labels_choose_the_loop():
    got, _ = paths("javascript", "function f(a) {\n outer: for (const x of a) {\n  while (x) { if (x) continue outer; else break; }\n }\n}", 2)
    assert "continue outer -repeat-> for (const x of a)" in got and "break -repeat-> for (const x of a)" in got


@pytest.mark.parametrize("language,source", [
    ("javascript", "function f(a) {\n do { go(); } while (a);\n}"), ("java", "class A { void f(boolean a) {\n do { go(); } while (a);\n} }"),
    ("kotlin", "fun f(a: Boolean) {\n do { go() } while (a)\n}"), ("ruby", "def f(a)\n begin\n  go()\n end while a\nend"), ("php", "<?php function f($a) {\n do { go(); } while ($a);\n}")])
def test_bottom_tested_loops_run_once_first(language, source):
    got, _ = paths(language, source, 2)
    assert {e.replace("$a", "a") for e in got} == edges("""
        start -next-> go()
        go() -next-> while a
        while a -repeat-> go()
        while a -done-> end""")


@pytest.mark.parametrize("language,source,caught", [
    ("javascript", "function f() {\n try { go(); } catch (e) { fix(); } finally { end2(); }\n}", "catch (e)"),
    ("java", "class A { void f() {\n try { go(); } catch (Exception e) { fix(); } finally { end2(); }\n} }", "catch (Exception e)"),
    ("csharp", "class A { void F() {\n try { go(); } catch (Exception e) { fix(); } finally { end2(); }\n} }", "catch (Exception e)"),
    ("php", "<?php function f() {\n try { go(); } catch (Exception $e) { fix(); } finally { end2(); }\n}", "catch (Exception $e)"),
    ("kotlin", "fun f() {\n try { go() } catch (e: Exception) { fix() } finally { end2() }\n}", "catch (e: Exception)"),
    ("ruby", "def f\n go()\nrescue => e\n fix()\nensure\n end2()\nend", "rescue => e")])
def test_errors_in_other_languages(language, source, caught):
    got, _ = paths(language, source, 2)
    last = "ensure" if language == "ruby" else "finally"
    assert got == edges(f"""
        start -next-> go()
        go() -exception-> {caught}
        go() -next-> {last}
        {caught} -next-> fix()
        fix() -next-> {last}
        fix() -exception-> {last}
        {last} -next-> end2()
        end2() -next-> end
        end2() -exception-> end""")


def test_rust_expressions_leave_early():
    got, r = paths("rust", """\
fn f(a: Option<i32>) -> Result<i32, E> {
  let Some(x) = a else { return Err(E); };
  let y = read(x)?;
  match y { 1 => go(), _ => { loop { break; } } }
  Ok(y)
}""")
    assert got == edges("""
        start -next-> let Some(x) = a
        let Some(x) = a -false-> return Err(E)
        return Err(E) -return-> end
        let Some(x) = a -true-> let y = read(x)?
        let y = read(x)? -return-> end
        let y = read(x)? -next-> match y
        match y -true-> 1 => go()
        match y -false-> _
        _ -next-> repeat for ever
        repeat for ever -true-> break
        1 => go() -next-> Ok(y)
        break -next-> Ok(y)
        Ok(y) -next-> end""")
    assert any("?" in n for n in r["notes"])


def test_kotlin_when_and_elvis():
    got, _ = paths("kotlin", "fun f(a: Int?): Int {\n val b = a ?: return 0\n when (b) { 1 -> one()\n else -> two() }\n return b\n}", 2)
    assert got == edges("""
        start -next-> val b = a ?: return 0
        val b = a ?: return 0 -false-> return 0
        return 0 -return-> end
        val b = a ?: return 0 -true-> when (b)
        when (b) -true-> 1 -> one()
        when (b) -false-> else -> two()
        1 -> one() -next-> return b
        else -> two() -next-> return b
        return b -return-> end""")


def test_ruby_blocks_modifiers_and_raise():
    got, _ = paths("ruby", "def f(xs)\n return 0 if xs.empty?\n xs.each do |x|\n  next unless x\n  go(x)\n end\n raise 'no'\nend", 2)
    assert got == edges("""
        start -next-> if xs.empty?
        if xs.empty? -true-> return 0
        return 0 -return-> end
        if xs.empty? -false-> xs.each
        xs.each -true-> unless x
        unless x -true-> next
        next -repeat-> xs.each
        unless x -false-> go(x)
        go(x) -repeat-> xs.each
        xs.each -done-> raise 'no'
        raise 'no' -exception-> end""")


def test_dead_code_and_endless_loops_are_said():
    r = control_flow("python", b"def f():\n    return 1\n    lost()\n", 1)
    assert [n["label"] for n in r["nodes"]][1:] == ["return 1", "end"] and any("line 3" in n for n in r["notes"])
    assert any("No path reaches the end" in n for n in control_flow("go", b"package p\nfunc f() {\n for { run() }\n}", 2)["notes"])


def test_c_goto_and_preprocessor():
    got, r = paths("c", "int f(int a) {\nagain:\n  a--;\n#ifdef FAST\n  quick();\n#else\n  slow();\n#endif\n  if (a) goto again;\n  return a;\n}", 3)
    assert {"goto again -repeat-> a--", "#ifdef FAST -true-> quick()", "#ifdef FAST -false-> slow()"} <= got
    assert any("Preprocessor" in n for n in r["notes"])


def test_the_function_that_is_meant():
    src = b"def outer(xs):\n    def inner(y):\n        return y\n    return list(map(lambda x: x + 1, xs))\n\nX = 1\n"
    assert control_flow("python", src, 3)["function"]["name"] == "inner"
    assert control_flow("python", src, 4)["function"]["name"] == "outer"  # a short lambda belongs to its function
    assert "not inside a function" in control_flow("python", src, 6)["reason"]
    js = b"app.get('/', function (req, res) {\n  const a = 1;\n  res.send(a);\n});\n"
    r = control_flow("javascript", js, 2)
    assert r["supported"] and any("unnamed function" in n for n in r["notes"])


@pytest.mark.parametrize(("language", "source", "lines"), [
    ("python", "@route(\"/x\")\n@guard\ndef f(a):\n    b = a\n    return b\n", (1, 2, 3, 5)),
    ("python", "class A:\n    def g(self):\n        return 1\n\n    @cached\n    def f(self, a):\n        b = a\n        return b\n", (5, 6, 8)),
    ("java", "class A {\n  /** Says what. */\n  @GetMapping(\"/x\")\n  @Valid\n  int f(int a) {\n    int b = a;\n    return b;\n  }\n}\n", (2, 3, 4, 5, 7)),
    ("typescript", "class A {\n  /** Says what. */\n  @Get(\"x\")\n  @Auth()\n  f(a: number) {\n    const b = a;\n    return b;\n  }\n}\n", (2, 3, 4, 5, 7)),
    ("typescript", "/**\n * Says what.\n */\nexport const f = (a: number) => {\n  const b = a;\n  return b;\n};\n", (1, 2, 4, 6)),
    ("csharp", "class A {\n  /// <summary>What</summary>\n  [HttpGet(\"x\")]\n  [Authorize]\n  int f(int a) {\n    var b = a;\n    return b;\n  }\n}\n", (2, 3, 4, 5, 7)),
    ("rust", "/// Says what.\n#[get(\"/x\")]\n#[inline]\nfn f(a: i32) -> i32 {\n    let b = a;\n    b\n}\n", (1, 2, 3, 4, 6))])
def test_what_stands_above_a_function_belongs_to_it(language, source, lines):
    for line in lines:
        r = control_flow(language, source.encode(), line)
        assert r["supported"] and r["function"]["name"] == "f", (line, r["reason"], r["function"])
        assert data_flow(language, source.encode(), line, "b")["supported"], line
        assert function_facts(language, source.encode(), line)["function"]["name"] == "f"


def test_a_comment_further_away_does_not_belong_to_a_function():
    source = b"/** About the file. */\n\nfunction f(a) {\n  return a;\n}\n"
    assert not control_flow("typescript", source, 1)["supported"] and not control_flow("python", b"# a remark\ndef f():\n    return 1\n", 1)["supported"]


def test_lua_branches_loops_and_errors():
    got, r = paths("lua", """\
function f(a)
  if a > 1 then
    one()
  elseif a then
    error("bad")
  else
    two()
  end
  repeat
    a = a - 1
  until a < 0
  for i, v in ipairs(a) do
    if v then break end
  end
  return a
end
""")
    assert got == edges("""
        start -next-> if a > 1
        if a > 1 -true-> one()
        if a > 1 -false-> if a
        if a -true-> error("bad")
        error("bad") -exception-> end
        if a -false-> two()
        one() -next-> a = a - 1
        two() -next-> a = a - 1
        a = a - 1 -next-> until a < 0
        until a < 0 -repeat-> a = a - 1
        until a < 0 -done-> for i, v in ipairs(a)
        for i, v in ipairs(a) -true-> if v
        if v -true-> break
        break -next-> return a
        if v -false-> for i, v in ipairs(a)
        for i, v in ipairs(a) -done-> return a
        return a -return-> end""")
    assert r["complexity"] == 6


def test_scala_expressions_and_handlers():
    got, _ = paths("scala", """\
class A { def f(a: Int): Int = {
  val t = if (a > 1) g(a) else h(a)
  a match {
    case 1 => one()
    case _ => other()
  }
  try { load(t) } catch {
    case e: IOException => failed(e)
  } finally { close() }
  t
} }
""")
    assert got >= edges("""
        if a > 1 -true-> g(a)
        if a > 1 -false-> h(a)
        match a -true-> case 1
        case 1 -next-> one()
        match a -false-> case _
        case _ -next-> other()
        load(t) -exception-> case e: IOException
        case e: IOException -next-> failed(e)
        load(t) -next-> finally
        finally -next-> close()
        close() -next-> t""")


def test_swift_guard_switch_and_catch():
    got, r = paths("swift", """\
func f(_ a: Int) throws -> Int {
  guard a > 0 else { return 0 }
  if a > 5 { one() } else if a > 3 { two() } else { three() }
  switch a {
  case 1: four()
  default: five()
  }
  do { try load(a) } catch { failed() }
  throw Bad.one
}
""")
    assert got == edges("""
        start -next-> if a > 0
        if a > 0 -false-> return 0
        return 0 -return-> end
        if a > 0 -true-> if a > 5
        if a > 5 -true-> one()
        if a > 5 -false-> if a > 3
        if a > 3 -true-> two()
        if a > 3 -false-> three()
        one() -next-> switch a
        two() -next-> switch a
        three() -next-> switch a
        switch a -true-> case 1
        switch a -false-> default
        case 1 -next-> four()
        default -next-> five()
        four() -next-> try load(a)
        five() -next-> try load(a)
        try load(a) -exception-> catch
        catch -next-> failed()
        try load(a) -next-> throw Bad.one
        failed() -next-> throw Bad.one
        throw Bad.one -exception-> end""")
    assert r["complexity"] == 6


def test_dart_handlers_and_loops():
    got, r = paths("dart", """\
class A { int f(int a) {
  for (var x in xs) { if (x) { continue; } use(x); }
  try { load(a); } on IOException catch (e) { failed(e); } finally { close(); }
  if (a > 1) { throw Bad(a); }
  return a;
} }
""", 2)
    assert got == edges("""
        start -next-> for (var x in xs)
        for (var x in xs) -true-> if x
        if x -true-> continue
        continue -repeat-> for (var x in xs)
        if x -false-> use(x)
        use(x) -repeat-> for (var x in xs)
        for (var x in xs) -done-> load(a)
        load(a) -exception-> IOException catch (e)
        load(a) -exception-> finally
        load(a) -next-> finally
        IOException catch (e) -next-> failed(e)
        failed(e) -next-> finally
        finally -next-> close()
        close() -exception-> end
        close() -next-> if a > 1
        if a > 1 -true-> throw Bad(a)
        throw Bad(a) -exception-> end
        if a > 1 -false-> return a
        return a -return-> end""")


def test_unsupported_languages_say_so():
    r = control_flow("bash", b"f() { a=1; }", 1)
    assert r["supported"] is False and "Bash" in r["reason"] and r["nodes"] == []
    r = data_flow("swift", b"func f() { let a = 1 }", 1, "a")
    assert r["supported"] is False and "Swift" in r["reason"] and "not yet" in r["reason"]
    assert data_flow("bash", b"f() { a=1; }", 1, "a")["supported"] is False


def test_long_functions_are_cut_honestly():
    straight = "def f(a):\n" + "".join(f"    a{i} = {i}\n" for i in range(120)) + "    return a\n"
    r = control_flow("python", straight.encode(), 1)
    assert not r["truncated"] and len(r["nodes"]) == 4 and "119 more steps" in r["nodes"][1]["label"] and any("joined" in n for n in r["notes"])
    branchy = "def f(a):\n" + "".join(f"    if a == {i}:\n        a = {i}\n" for i in range(150))
    r = control_flow("python", branchy.encode(), 1)
    assert r["truncated"] and len(r["nodes"]) == flow.MAX_NODES + 1 and any("first 160 are shown" in n for n in r["notes"]) and r["complexity"] == 151
    deep = "def f(a):\n    return " + "(" * 3000 + "a" + ")" * 3000 + "\n"
    assert isinstance(control_flow("python", deep.encode(), 1)["supported"], bool)  # and no crash


# ---- data flow -----------------------------------------------------------------------
def test_reaching_definitions():
    got, r = links("python", """\
def f(prices, rate=1):
    total = 0
    for p in prices:
        if p < 0:
            continue
        total += p * rate
    if total > 10:
        total = cap(total)
    return total
""", "total")
    v = "verified"
    assert got == {(2, 6, v), (6, 6, v), (2, 7, v), (6, 7, v), (2, 8, v), (6, 8, v), (2, 9, v), (6, 9, v), (8, 9, v)}
    assert [(d["line"], d["kind"], d["from"]) for d in r["definitions"]] == [(2, "assignment", []), (6, "update", ["total", "p", "rate"]), (8, "assignment", ["total"])]
    assert [(u["line"], u["kind"]) for u in r["uses"]] == [(6, "update"), (7, "condition"), (8, "argument"), (9, "returned")]
    assert set(r["names"]) == {"prices", "rate", "total", "p"}


def test_an_overwritten_value_does_not_arrive():
    assert links("python", "def f(a):\n    a = 1\n    a = 2\n    return a\n", "a")[0] == {(3, 4, "verified")}


def test_a_failed_assignment_did_not_happen():
    got, _ = links("python", "def f(a):\n    x = None\n    try:\n        x = load(a)\n    except E:\n        log(x)\n    return x\n", "x")
    assert got == {(2, 6, "verified"), (2, 7, "verified"), (4, 7, "verified")}


def test_changes_in_place_and_through_another_name_are_inferred():
    got, r = links("python", "def f(a):\n    out = []\n    b = out\n    b.append(a)\n    out[0] = 3\n    return out\n", "out")
    assert got == {(2, 3, "verified"), (2, 5, "verified"), (4, 5, "inferred"), (2, 6, "verified"), (4, 6, "inferred"), (5, 6, "verified")}
    assert any("same object" in n for n in r["notes"])


def test_nested_functions_are_inferred():
    got, _ = links("javascript", "function f(a) {\n  let n = 0;\n  a.forEach(v => { n += v; });\n  return n;\n}", "n")
    assert got == {(2, 3, "inferred"), (2, 4, "verified"), (3, 4, "inferred")}


def test_shadowed_names_stay_apart():
    src = "function f(a) {\n  let x = 1;\n  if (a) {\n    let x = 2;\n    use(x);\n  }\n  return x;\n}"
    assert links("javascript", src, "x", 7)[0] == {(2, 7, "verified")} and links("javascript", src, "x", 5)[0] == {(4, 5, "verified")}
    rust = "fn f(a: Option<i32>) -> i32 {\n  let x = 1;\n  if let Some(x) = a {\n    return x;\n  }\n  x\n}"
    assert links("rust", rust, "x", 2)[0] == {(2, 6, "verified")} and links("rust", rust, "x", 4)[0] == {(3, 4, "verified")}


SUM = {(2, 3, "verified"), (3, 3, "verified"), (2, 4, "verified"), (3, 4, "verified")}


@pytest.mark.parametrize("language,source,name", [
    ("typescript", "function f(xs: number[]) {\n let s = 0;\n for (const x of xs) s += x;\n return s;\n}", "s"),
    ("jsx", "function f(xs) {\n var s = 0;\n for (const x of xs) s += x;\n return <b>{s}</b>;\n}", "s"),
    ("java", "class A { int f(int[] xs) {\n int s = 0;\n for (int x : xs) s += x;\n return s;\n} }", "s"),
    ("go", "package p; func f(xs []int) int {\n s := 0\n for _, x := range xs { s += x }\n return s\n}", "s"),
    ("csharp", "class A { int F(int[] xs) {\n int s = 0;\n foreach (var x in xs) s += x;\n return s;\n} }", "s"),
    ("c", "int f(int *xs, int n) {\n int s = 0;\n for (int i = 0; i < n; i++) s += xs[i];\n return s;\n}", "s"),
    ("cpp", "int f(const std::vector<int>& xs) {\n int s = 0;\n for (auto x : xs) s += x;\n return s;\n}", "s"),
    ("php", "<?php function f($xs) {\n $s = 0;\n foreach ($xs as $x) $s += $x;\n return $s;\n}", "$s"),
    ("ruby", "def f(xs)\n s = 0\n xs.each { |x| s += x }\n s\nend", "s"),
    ("rust", "fn f(xs: &[i32]) -> i32 {\n let mut s = 0;\n for x in xs { s += x; }\n s\n}", "s"),
    ("kotlin", "fun f(xs: List<Int>): Int {\n var s = 0\n for (x in xs) { s += x }\n return s\n}", "s")])
def test_a_running_total_in_every_language(language, source, name):
    got, r = links(language, source, name, 2)
    assert got == SUM
    assert [d["kind"] for d in r["definitions"]] == ["assignment", "update"] and any(x.lstrip("$") in ("x", "xs") for x in r["definitions"][1]["from"]) and r["uses"][-1]["kind"] in ("returned", "read")


def test_values_in_lua_and_scala():
    got, _ = links("lua", "local function f(a)\n  local t = a\n  for i, v in ipairs(a) do\n    t = t + v\n  end\n  if a then local t = 5 end\n  return t\nend\n", "t", 2)
    assert got == {(2, 4, "verified"), (4, 4, "verified"), (2, 7, "verified"), (4, 7, "verified")}
    got, _ = links("scala", "class A { def f(xs: List[Int]): Int = {\n  var t = 0\n  for (x <- xs) {\n    t += x\n  }\n  t\n} }\n", "t", 2)
    assert got == {(2, 4, "verified"), (4, 4, "verified"), (2, 6, "verified"), (4, 6, "verified")}


def test_values_from_outside_the_function():
    src = "import os\nLIMIT = 3\ndef f():\n    os.stat(LIMIT)\n"
    assert links("python", src, "LIMIT", 4)[0] == {(2, 4, "verified")} and links("python", src, "os", 4)[1]["definitions"][0]["kind"] == "import"
    got, r = links("python", "class A:\n    def f(self):\n        self.n += 1\n        return self.n\n", "self.n", 3)
    assert got == {(2, 3, "inferred"), (3, 4, "verified")} and any("belongs to the object" in n for n in r["notes"])
    r = data_flow("python", src.encode(), 4, "nothing")
    assert r["supported"] is False and "not a variable" in r["reason"]


# ---- over HTTP --------------------------------------------------------------------------
def get(client, repo, what, **params):
    r = client.get(f"/api/repositories/{repo['id']}/{what}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def find(client, repo, name):
    return next(s for s in get(client, repo, "search", q=name, mode="symbols")["symbols"] if s["name"] == name)


PRICING = "backend/app/services/pricing.py"


def test_control_flow_endpoint_follows_the_contract(client, bookshop):
    r = get(client, bookshop, "control-flow", path=PRICING, line=9)
    assert set(r) == {"supported", "reason", "symbol", "complexity", "truncated", "notes", "nodes", "edges"}
    assert r["symbol"]["name"] == "subtotal" and r["symbol"]["path"] == PRICING and r["symbol"]["id"]
    assert all(set(n) == {"id", "kind", "label", "start", "end"} for n in r["nodes"]) and {e["kind"] for e in r["edges"]} <= {"next", "true", "false", "repeat", "done", "exception", "return"}
    assert get(client, bookshop, "control-flow", path="README.md", line=1)["supported"] is False
    assert client.get(f"/api/repositories/{bookshop['id']}/control-flow", params={"path": "nope.py", "line": 1}).status_code == 404


def test_analysis_is_private(new_client, bookshop):
    other = new_client("stranger@example.com")
    for what in ("control-flow?path=README.md&line=1", "data-flow?path=README.md&line=1&name=x", "summary?level=repository"):
        assert other.get(f"/api/repositories/{bookshop['id']}/{what}").status_code == 404


def test_data_flow_crosses_into_callers_and_callees(client, bookshop):
    s = find(client, bookshop, "order_total")
    r = get(client, bookshop, "data-flow", path=PRICING, line=s["start"], name="prices")
    assert set(r) == {"supported", "reason", "symbol", "name", "notes", "definitions", "uses", "links", "crossings", "names"}
    out = [c for c in r["crossings"] if c["direction"] == "out"]
    lines = get(client, bookshop, "data-flow", path=PRICING, line=s["start"], name="lines")
    into = [c for c in lines["crossings"] if c["direction"] == "in"]
    assert ("subtotal", "prices", "verified") in {(c["symbol"]["name"], c["parameter"], c["certainty"]) for c in out}
    assert [(c["symbol"]["name"], c["parameter"], c["text"], c["line"], c["certainty"]) for c in into][0] == ("place_order", "lines", "reserved", 27, "verified")


def test_summaries_climb_from_symbol_to_repository(client, bookshop):
    s = find(client, bookshop, "order_total")
    level, key, seen = "symbol", str(s["id"]), []
    while True:
        x = get(client, bookshop, "summary", level=level, key=key)
        assert x["summary"] and x["provenance"] in ("documentation", "structure", "name") and x["title"] and (x["level"], x["key"]) == (level, key)
        assert x["facts"] and all(f["text"] and f["path"] and f["line"] >= 1 for f in x["facts"])
        seen.append(level)
        if x["parent"] is None:
            break
        child = (level, key)
        level, key = x["parent"]["level"], x["parent"]["key"]
        assert child in {(c["level"], c["key"]) for c in get(client, bookshop, "summary", level=level, key=key)["children"]}
    assert seen == ["symbol", "file", "module", "repository"]
    assert "bookshop" in x["summary"] and x["provenance"] == "documentation"
    for level, key in (("file", "nope"), ("module", "nope"), ("symbol", "999999999"), ("symbol", "x")):
        assert client.get(f"/api/repositories/{bookshop['id']}/summary", params={"level": level, "key": key}).status_code == 404


# ---- change risk and honesty -------------------------------------------------------------
@pytest.fixture(scope="module")
def shop(client):
    return import_zip(client, {
        "app/__init__.py": "", "app/tax.py": "def tax(x):\n    return x * 2\n\n\ndef lonely(x):\n    return x\n\n\ndef hinted(x):\n    return x\n",
        "app/use.py": "from app.tax import tax\n\n\ndef a():\n    return tax(1)\n\n\ndef b():\n    return tax(2)\n\n\ndef later(m):\n    return getattr(m, 'hinted')(1)\n",
        "tests/test_app.py": "import app.use as u\n\n\ndef test_hint():\n    fn = 'hinted'\n    assert u.later(__import__('app.tax')) or fn\n",
        "server.go": "package main\n\nfunc unused() int { return 1 }\n"}, "shop")


def test_risk_counts_what_relies_on_it(client, shop, bookshop):
    r = get(client, shop, f"impact/{find(client, shop, 'tax')['id']}")["risk"]
    assert set(r) == {"level", "score", "reasons"} and 0 < r["score"] <= 1
    assert any("2 places use it directly" in x for x in r["reasons"])
    big = get(client, bookshop, f"impact/{find(client, bookshop, 'charge_card')['id']}")["risk"]
    assert any("web address" in x for x in big["reasons"]) and big["score"] > r["score"]


def test_an_unseen_test_in_a_weakly_resolved_file_is_never_low_risk(client):
    # One caller and a test that only mentions the name: few points, so only the uncertainty keeps this from being low.
    repo = import_zip(client, {"tool.py": "def once(x):\n    return x\n\n\ndef main():\n    return once(1)\n\n\nif __name__ == '__main__':\n    main()\n",
                               "tests/test_tool.py": "NAME = 'once'\n"}, "floor")
    risk = get(client, repo, f"impact/{find(client, repo, 'once')['id']}")["risk"]
    assert risk["score"] == 0.3 and risk["level"] == "medium", risk


def test_missing_evidence_is_not_reported_as_a_fact(client, shop):
    im = get(client, shop, f"impact/{find(client, shop, 'lonely')['id']}")
    assert im["risk"]["level"] != "low"  # Python calls are often unresolved: not knowing is not safety
    text = json.dumps(im["risk"])
    assert "No caller was found. Calls through dynamic code" in text and "No test that calls it was found" in text
    im = get(client, shop, f"impact/{find(client, shop, 'hinted')['id']}")
    assert {(m["path"], m["test"], m["certainty"]) for m in im["mentions"]} == {("app/use.py", False, "inferred"), ("tests/test_app.py", True, "inferred")}
    assert any("1 test file mentions its name" in x for x in im["risk"]["reasons"]) and any("1 other file mentions its name" in x for x in im["risk"]["reasons"])


def test_answers_do_not_claim_that_nothing_exists(client, shop):
    from test_api import ask

    a = ask(client, shop, "What could break if I change `hinted`?")["content"]
    assert "mentioned in" in a and "tests/test_app.py" in a and "would not be caught" not in a and "inferred" in a
    a = ask(client, shop, "Who calls `lonely`?")["content"]
    assert "No call to" in a and "may be missing from the index" in a
    for name in ("hinted", "lonely"):
        s = find(client, shop, name)
        ex = client.post(f"/api/repositories/{shop['id']}/explain", json={"path": s["path"], "start": s["start"], "end": s["end"]}).json()
        assert "No caller was found. Calls through dynamic code" in ex["repository_role"] and "or not at all" not in ex["repository_role"]
    assert not re.search(r"not used|unused|never called", a)


# ---- analysis that never ends -----------------------------------------------------------
@pytest.fixture
def slow(client, monkeypatch):
    """A repository with files that hang, crash or fail in analysis, and short deadlines."""
    import slow_analysis

    from codescope.services import analysis_jobs, isolated

    repo = import_zip(client, {
        "hang.py": 'def helper(a):\n    """Doubles a number."""\n    return a * 2\n\n\ndef target(b):\n    """Uses the helper."""\n    c = helper(b)\n    return c  # HANG\n',
        "crash.py": "def dies(a):\n    return a  # CRASH\n",
        "raise.py": "def fails(a):\n    return a  # RAISE\n",
        "good.py": "def fine(a):\n    return a\n"}, "slow")
    isolated.interactive(slow_analysis.explain, [], [], seconds=60)  # start a process, so that only the work is timed
    analysis_jobs.forget()
    monkeypatch.setattr(analysis_jobs, "SECONDS", 1.0)
    monkeypatch.setattr(analysis_jobs, "BATCH_SECONDS", 6.0)
    for name, fn in (("run_explain", slow_analysis.explain), ("run_control_flow", slow_analysis.control_flow), ("run_data_flow", slow_analysis.data_flow)):
        monkeypatch.setattr(analysis_jobs, name, fn)
    yield repo
    analysis_jobs.forget()


def test_a_file_that_hangs_gives_a_normal_answer_and_is_remembered(client, slow):
    url = f"/api/repositories/{slow['id']}/explain"
    began = time.monotonic()
    r = client.post(url, json={"path": "hang.py", "start": 6, "end": 9, "level": "beginner"})
    assert r.status_code == 200 and time.monotonic() - began < 15
    x = r.json()
    assert any("took too long" in t for t in x["limits"]) and (x["start"], x["end"]) == (6, 9)
    assert "Uses the helper" in x["simple"] and "helper" in x["repository_role"]
    began = time.monotonic()
    again = client.post(url, json={"path": "hang.py", "start": 6, "end": 9, "level": "deep"}).json()  # another level reads the same code
    assert time.monotonic() - began < 0.9 and any("took too long" in t for t in again["limits"])
    assert not client.post(url, json={"path": "good.py", "start": 1, "end": 2, "level": "beginner"}).json()["limits"]


def test_the_rest_of_the_api_answers_while_analysis_hangs(client, slow):
    out = {}
    t = threading.Thread(target=lambda: out.update(r=client.post(f"/api/repositories/{slow['id']}/explain", json={"path": "hang.py", "start": 6, "end": 9}).status_code))
    t.start()
    began = time.monotonic()
    assert client.get("/api/languages").status_code == 200 and time.monotonic() - began < 0.9
    t.join(20)
    assert out == {"r": 200}


@pytest.mark.parametrize(("path", "said"), [("crash.py", "ended unexpectedly"), ("raise.py", "ended unexpectedly")])
def test_analysis_that_dies_or_fails_gives_a_normal_answer(client, slow, path, said):
    r = client.post(f"/api/repositories/{slow['id']}/explain", json={"path": path, "start": 1, "end": 2})
    assert r.status_code == 200 and any(said in t for t in r.json()["limits"])


def test_flows_that_hang_keep_their_shape(client, slow):
    base = f"/api/repositories/{slow['id']}"
    c = client.get(f"{base}/control-flow", params={"path": "hang.py", "line": 8}).json()
    assert c["supported"] is False and "took too long" in c["reason"] and c["nodes"] == [] and c["edges"] == []
    d = client.get(f"{base}/data-flow", params={"path": "good.py", "line": 1, "name": "a"}).json()
    assert d["supported"] is False and "took too long" in d["reason"] and d["definitions"] == [] and d["crossings"] == []


def test_lessons_summaries_and_answers_survive_a_file_that_hangs(client, slow):
    base = f"/api/repositories/{slow['id']}"
    sid = client.get(f"{base}/search", params={"q": "target", "mode": "symbols"}).json()["symbols"][0]["id"]
    assert client.get(f"{base}/summary", params={"level": "symbol", "key": str(sid)}).status_code == 200
    for x in client.get(f"{base}/lessons").json():
        assert client.get(f"{base}/lessons/{x['key']}").status_code == 200
    r = client.post(f"{base}/ask", json={"question": "What does `target` do?"})
    assert '"done"' in r.text and "took too long" in r.text


def test_a_busy_server_answers_429(client, slow, monkeypatch):
    from codescope.services import isolated

    def busy(*_, **__):
        raise isolated.Busy("busy")

    monkeypatch.setattr(isolated, "interactive", busy)
    base = f"/api/repositories/{slow['id']}"
    assert client.post(f"{base}/explain", json={"path": "good.py", "start": 1, "end": 2}).status_code == 429
    assert client.get(f"{base}/control-flow", params={"path": "good.py", "line": 1}).status_code == 429
    r = client.post(f"{base}/ask", json={"question": "What does `fine` do?"})
    assert '"error"' in r.text and "busy" in r.text


def test_a_file_not_analysed_at_import_is_not_analysed_on_request(client, slow, monkeypatch):
    from codescope.db import session_scope
    from codescope.models import NOT_ANALYSED, File
    from codescope.services import isolated

    with session_scope() as db:
        db.execute(update(File).where(File.path == "good.py", File.version_id == slow["version"]["id"]).values(note=f"{NOT_ANALYSED}: took too long"))
        db.commit()
    monkeypatch.setattr(isolated, "interactive", lambda *_, **__: pytest.fail("the file was analysed"))
    base = f"/api/repositories/{slow['id']}"
    notes = {f["path"]: f["note"] for f in client.get(f"{base}/tree").json()["files"]}
    assert notes["good.py"] == "Not analysed: took too long" and notes["crash.py"] == ""
    assert any("not analysed" in t for t in client.post(f"{base}/explain", json={"path": "good.py", "start": 1, "end": 2}).json()["limits"])
    assert "not analysed" in client.get(f"{base}/control-flow", params={"path": "good.py", "line": 1}).json()["reason"]


def test_one_person_cannot_start_unlimited_heavy_requests(client, slow, monkeypatch):
    from codescope import security

    uid = client.get("/api/me").json()["id"]
    base = f"/api/repositories/{slow['id']}"
    held = [security.slot(None, uid, name) for name in ("explain", "ask", "control-flow", "data-flow", "summary", "lesson", "document") for _ in range(3)]
    for h in held:
        h.__enter__()
    try:
        at = {"path": "good.py", "line": 1}
        got = [client.post(f"{base}/explain", json={"path": "good.py", "start": 1, "end": 1}), client.post(f"{base}/ask", json={"question": "What is this?"}), client.get(f"{base}/control-flow", params=at),
               client.get(f"{base}/data-flow", params=at), client.get(f"{base}/summary"), client.get(f"{base}/lessons"), client.post(f"{base}/documents", json={"kind": "overview"})]
        assert [r.status_code for r in got] == [429] * 7
    finally:
        for h in held:
            h.__exit__(None, None, None)


def test_lessons_are_explained_in_one_batch(client, shop, monkeypatch):
    from codescope.services import analysis_jobs, isolated

    analysis_jobs.forget()
    calls = []
    real = isolated.interactive
    monkeypatch.setattr(isolated, "interactive", lambda fn, *a, **k: calls.append(fn.__name__) or real(fn, *a, **k))
    base = f"/api/repositories/{shop['id']}"
    keys = [x["key"] for x in client.get(f"{base}/lessons").json()]
    for key in keys:
        calls.clear()
        assert client.get(f"{base}/lessons/{key}").status_code == 200
        assert len(calls) <= 1, (key, calls)
        calls.clear()
        client.get(f"{base}/lessons/{key}")
        assert calls == [], "the second time comes from memory"


def test_remembered_results_are_bounded_and_not_shared():
    from codescope.services.analysis_jobs import Bounded

    b = Bounded(2)
    for i in range(3):
        b.put(i, i)
    assert [b.get(i) for i in range(3)] == [None, 1, 2]
    old = Bounded(2, ttl=0)
    old.put(1, 1)
    time.sleep(0.02)
    assert old.get(1) is None


def test_reading_a_whole_repository_stops_at_the_time_limit(client, shop, monkeypatch):
    from codescope.services import graph

    base = f"/api/repositories/{shop['id']}/search"
    assert client.get(base, params={"q": "zzz_absent", "mode": "text"}).json()["text"]["truncated"] is False
    monkeypatch.setattr(graph, "SEARCH_SECONDS", -1.0)
    assert client.get(base, params={"q": "zzz_absent", "mode": "text"}).json()["text"]["truncated"] is True


def test_a_file_with_very_many_functions_does_not_load_them_all(client):
    from sqlalchemy import event

    from codescope.models import Symbol

    repo = import_zip(client, {"many.js": "function f(){}\n" * 5500 + "class Big {\n  a() {}\n  b() {}\n}\n", "small.js": "function g(){}\n"}, "many")
    base, loaded = f"/api/repositories/{repo['id']}", [0]

    def count(*_):
        loaded[0] += 1

    event.listen(Symbol, "load", count)
    try:
        for path, params in (("/context", {"start": 1, "end": 1}), ("/control-flow", {"line": 1}), ("/data-flow", {"line": 1}), ("/definition", {"line": 1, "name": "f"})):
            loaded[0] = 0
            assert client.get(base + path, params={"path": "many.js"} | params).status_code == 200
            assert loaded[0] < 500, (path, loaded[0])
    finally:
        event.remove(Symbol, "load", count)
    f = client.get(f"{base}/file", params={"path": "many.js"}).json()
    assert f["symbols_truncated"] is True and len(f["symbols"]) == 5000 and "Big" in {s["name"] for s in f["symbols"]}
    assert client.get(f"{base}/file", params={"path": "small.js"}).json()["symbols_truncated"] is False


def analysed(monkeypatch):
    """Record what is really sent to an analysis process."""
    from codescope.services import isolated

    calls, real = [], isolated.interactive
    monkeypatch.setattr(isolated, "interactive", lambda fn, *a, **k: calls.append(fn.__name__) or real(fn, *a, **k))
    return calls


def test_a_file_is_left_alone_only_after_several_parts_failed(client, slow, monkeypatch):
    from codescope.services import analysis_jobs

    calls, url = analysed(monkeypatch), f"/api/repositories/{slow['id']}/explain"
    for n, (a, b) in enumerate(((1, 3), (6, 9), (1, 9)), 1):
        client.post(url, json={"path": "hang.py", "start": a, "end": b})
        assert len(calls) == n  # a different part is still tried
    x = client.post(url, json={"path": "hang.py", "start": 2, "end": 2}).json()
    assert len(calls) == 3 and any("took too long" in t for t in x["limits"])
    monkeypatch.setattr(analysis_jobs, "REST", 0)
    client.post(url, json={"path": "hang.py", "start": 2, "end": 2})
    assert len(calls) == 4


def test_a_failure_is_never_shared_with_another_account(slow, new_client, monkeypatch, client):
    other = new_client("neighbour@example.com")
    theirs = import_zip(other, {"hang.py": "def helper(a):\n    return a  # HANG\n"}, "same")
    mine = import_zip(client, {"hang.py": "def helper(a):\n    return a  # HANG\n"}, "same")
    calls = analysed(monkeypatch)
    for _ in range(2):
        client.post(f"/api/repositories/{mine['id']}/explain", json={"path": "hang.py", "start": 1, "end": 2})
    assert len(calls) == 1
    other.post(f"/api/repositories/{theirs['id']}/explain", json={"path": "hang.py", "start": 1, "end": 2})
    assert len(calls) == 2


def test_a_failed_batch_does_not_block_its_parts(client, slow, monkeypatch):
    from codescope.db import session_scope
    from codescope.models import Repository
    from codescope.services import analysis_jobs
    from codescope.services.graph import RepoGraph

    with session_scope() as db:
        g = RepoGraph.current(db, db.get(Repository, slow["id"]))
        bad, good = g.file("hang.py"), g.file("good.py")
        calls = analysed(monkeypatch)
        both = analysis_jobs.explain_all(g, [(good, 1, 2, "beginner"), (bad, 1, 3, "beginner")])
        assert both[0]["lines"] and not both[0]["limits"] and any("took too long" in t for t in both[1]["limits"])
        assert len(calls) == 3  # together, then each half
        analysis_jobs.explain_all(g, [(good, 1, 2, "beginner"), (bad, 1, 3, "beginner")])
        assert len(calls) == 3  # the good part is known, and only the bad one is remembered as failed
        assert analysis_jobs.explain(g, bad, 6, 9, "beginner")["limits"] and len(calls) == 4


def test_every_repository_route_shares_a_limit_per_person(client, shop, new_client):
    from codescope import security

    base, uid = f"/api/repositories/{shop['id']}", client.get("/api/me").json()["id"]
    held = [security.slot(None, uid, "repository", 8) for _ in range(8)]
    for h in held:
        h.__enter__()
    try:
        for path in ("/tree", "/context?path=server.go", "/file?path=server.go", "/search?q=tax", "/definition?path=server.go&line=1&name=x", "/flows", "/flow/1", "/impact/1", "/architecture"):
            r = client.get(base + path)
            assert r.status_code == 429 and 0 < int(r.headers["Retry-After"]) <= 5, path
        assert new_client("calm@example.com").get("/api/projects").status_code == 200
    finally:
        for h in held:
            h.__exit__(None, None, None)
    assert client.get(f"{base}/tree").status_code == 200  # and the places are given back
    assert not security._slots.get((uid, "repository"))


def test_the_newest_explanation_waits_a_moment_for_a_place(client, shop):
    from codescope import security

    uid, url = client.get("/api/me").json()["id"], f"/api/repositories/{shop['id']}/explain"
    body = {"path": "app/tax.py", "start": 1, "end": 2}
    held = [security.slot(None, uid, "explain") for _ in range(3)]
    for h in held:
        h.__enter__()
    threading.Timer(0.3, lambda: held[0].__exit__(None, None, None)).start()
    try:
        assert client.post(url, json=body).status_code == 200
        with security.slot(None, uid, "explain"):
            began = time.monotonic()
            assert client.post(url, json=body).status_code == 429 and 0.8 < time.monotonic() - began < 5
    finally:
        for h in held[1:]:
            h.__exit__(None, None, None)


@pytest.mark.parametrize("version", ["2.3", "2.4"])  # servers report a lost client in two ways
@pytest.mark.parametrize("path", ["ask", "context"])
def test_a_client_that_leaves_gives_its_place_back(app, client, shop, monkeypatch, version, path):
    import asyncio

    from codescope import security
    from codescope.ai import assistant

    ended = []

    def endless(*_):
        try:
            while True:
                time.sleep(0.01)
                yield {"type": "text", "text": "x"}
        finally:
            ended.append(True)

    monkeypatch.setattr(assistant, "answer", endless)
    uid, body = client.get("/api/me").json()["id"], json.dumps({"question": "What is this?"}).encode() if path == "ask" else b""
    headers = [(b"host", b"testserver"), (b"x-codescope", b"1"), (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"cookie", "; ".join(f"{k}={v}" for k, v in client.cookies.items()).encode())]
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": version}, "http_version": "1.1", "method": "POST" if path == "ask" else "GET", "scheme": "http", "path": f"/api/repositories/{shop['id']}/{path}",
             "raw_path": b"", "root_path": "", "query_string": b"" if path == "ask" else b"path=server.go", "headers": headers, "client": ("127.0.0.1", 1), "server": ("testserver", 80), "state": {}}
    status = []

    async def run():
        sent, gone = 0, asyncio.Event()
        first = [True]

        async def receive():
            if first[0]:
                first[0] = False
                return {"type": "http.request", "body": body, "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal sent
            if message["type"] == "http.response.start":
                status.append(message["status"])
            sent += 1
            if sent > 4 or path == "context":
                gone.set()
                if version == "2.4":
                    raise OSError("the client is gone")

        try:
            await asyncio.wait_for(app(scope, receive, send), 20)
        except TimeoutError:
            raise
        except Exception:
            pass  # a server ignores this too

    asyncio.run(run())
    assert status == [200] and (ended == [True] or path == "context")
    assert not [k for k in security._slots if k[0] == uid and security._slots[k]]

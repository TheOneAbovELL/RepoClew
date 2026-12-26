"""The words of lessons and stories lie apart from the code. Nothing may be missing, unused or filled wrongly, in any language."""

import ast
import json
import re
from pathlib import Path

import pytest

from repoclew.intel import texts
from repoclew.intel.technologies import TECHNOLOGIES

CODE = Path(texts.HERE).parents[1]
WORDS = json.loads((texts.HERE / "en" / "lessons.json").read_text("utf-8"))


def gaps(text: str) -> set[int]:
    return {int(m) for m in re.findall(r"\{(\d+)\}", re.sub(r"\{\{|\}\}", "", text))}


def test_every_text_is_there_is_used_and_gets_its_values():
    used, wrong = set(), []
    for file in CODE.rglob("*.py"):
        for n in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "say" and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                key = n.args[0].value
                used.add(key)
                if key not in WORDS or gaps(WORDS[key]) != set(range(len(n.args) - 1)):
                    wrong.append(f"{file.name}:{n.lineno} {key}")
    assert not wrong and used == WORDS.keys(), (wrong, sorted(WORDS.keys() - used)[:10])


def test_values_and_braces(monkeypatch):
    monkeypatch.setattr(texts, "table", lambda name: {"a": "{1} before {0}, {{as it is}}"})
    assert texts.say("a", 1, "two") == "two before 1, {as it is}"


@pytest.mark.parametrize("folder", [p for p in texts.HERE.iterdir() if p.is_dir() and p.name not in ("en", "__pycache__")] or [None])
def test_other_languages_fit(folder):
    if folder is None:
        pytest.skip("there is no other language yet")
    for key, text in json.loads((folder / "lessons.json").read_text("utf-8")).items():
        assert key in WORDS and (not text or gaps(text) == gaps(WORDS[key])), key


def test_another_language_falls_back_to_english(tmp_path, monkeypatch):
    first, second = list(WORDS)[:2]
    for name in ("en", "de"):
        (tmp_path / name).mkdir()
    (tmp_path / "en" / "lessons.json").write_text(json.dumps(WORDS), "utf-8")
    (tmp_path / "de" / "lessons.json").write_text(json.dumps({first: "Hallo", second: ""}), "utf-8")
    monkeypatch.setattr(texts, "HERE", tmp_path)
    before = texts.language()
    try:
        texts.use("de")
        assert texts.table("lessons")[first] == "Hallo" and texts.table("lessons")[second] == WORDS[second]
        with pytest.raises(ValueError):
            texts.use("../de")
    finally:
        monkeypatch.undo()
        texts.use(before)
        texts.table.cache_clear()


def test_every_technology_has_words_and_an_official_page():
    words = json.loads((texts.HERE / "en" / "technologies.json").read_text("utf-8"))
    assert words.keys() == TECHNOLOGIES.keys()
    for t in TECHNOLOGIES.values():
        assert t.docs.startswith("https://") and all((t.plain, t.exact, t.why, t.without, t.terms, t.limits, t.fails)), t.id

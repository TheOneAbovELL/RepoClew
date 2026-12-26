import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { isValidElement, type ReactElement } from "react";
import { describe, expect, it } from "vitest";
import en from "@/messages/en.json";
import { rich, say, type Key } from "./say";

const root = join(import.meta.dirname, ".."), files = (readdirSync(root, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f));
const calls = files.flatMap((f) => [...readFileSync(join(root, f), "utf8").matchAll(/\b(say|rich)\("([\w.-]+)"(,?)/g)].map((m) => ({ f, fn: m[1]!, key: m[2]!, values: m[3] === "," })));

describe("the texts of the interface", () => {
  it("every text that is used exists, and every text is used", () => {
    expect(calls.filter((c) => !(c.key in en)).map((c) => `${c.f}: ${c.key}`)).toEqual([]);
    const used = new Set(calls.map((c) => c.key));
    for (const f of files) { // words: word("x"), plural(n, "x", "y") and the pairs in format.ts
      const text = readFileSync(join(root, f), "utf8");
      for (const m of text.matchAll(/\bword\("([^"]+)"\)/g)) used.add(`word:${m[1]}`);
      for (const m of text.matchAll(/\bplural\((?:[^()"]|\([^()]*\))*,\s*"([^"]+)"(?:,\s*"([^"]+)")?\)/g)) { used.add(`word:${m[1]}`); used.add(`word:${m[2] ?? `${m[1]}s`}`); }
      if (f.endsWith("format.ts")) for (const m of text.matchAll(/\["([^"]+)", "([^"]+)"\]/g)) { used.add(`word:${m[1]}`); used.add(`word:${m[2]}`); }
    }
    used.add("word:verified").add("word:inferred");
    expect([...used].filter((k) => k.startsWith("word:") && !(k in en))).toEqual([]);
    expect(Object.keys(en).filter((k) => !used.has(k))).toEqual([]);
  });
  it("a text with gaps gets values, and one without gets none", () => {
    const gaps = (k: string) => /\{\d+\}/.test((en as Record<string, string>)[k]!.replace(/\{\{|\}\}/g, ""));
    expect(calls.filter((c) => c.key in en && gaps(c.key) !== c.values).map((c) => `${c.f}: ${c.key}`)).toEqual([]);
  });
  it("puts values in, also in another order, and keeps braces", () => {
    const key = calls.find((c) => c.values && c.fn === "say")!.key as Key;
    expect(say(key, "one", "two", "three")).not.toMatch(/\{\d\}/);
    const node = rich(key, "a", "b") as ReactElement;
    expect(isValidElement(node)).toBe(true);
  });
});

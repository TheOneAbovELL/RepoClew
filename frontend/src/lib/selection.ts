import { say } from "@/lib/say";
import type { ExplainLine, FileSymbol } from "./types";

export interface Selection { path: string; start: number; end: number; whole: boolean }

/** Lines meant by an editor selection. A drag that ends at the very start of a line does not include that line. */
export function linesOf(s: { startLineNumber: number; startColumn: number; endLineNumber: number; endColumn: number }): { start: number; end: number } {
  const end = s.endColumn === 1 && s.endLineNumber > s.startLineNumber ? s.endLineNumber - 1 : s.endLineNumber;
  return { start: s.startLineNumber, end };
}

export const sameSelection = (a: Selection | null, b: Selection | null): boolean =>
  a === b || (!!a && !!b && a.path === b.path && a.whole === b.whole && (a.whole || (a.start === b.start && a.end === b.end)));

const PASSIVE = new Set(["key", "variable", "selector", "element"]);

/** Symbols around a line, outermost first. */
export function enclosing(symbols: readonly FileSymbol[], line: number): FileSymbol[] {
  return symbols.filter((s) => s.start <= line && s.end >= line && !PASSIVE.has(s.kind)).sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start);
}

/** The next larger symbol around a range, or null when only the whole file is larger. */
export function widen(symbols: readonly FileSymbol[], start: number, end: number): FileSymbol | null {
  return enclosing(symbols, start).filter((s) => s.end >= end && (s.start < start || s.end > end)).at(-1) ?? null;
}

/** Which explanation row belongs to a line of code: the smallest range that holds it. */
export function rowForLine(rows: readonly ExplainLine[], line: number): number {
  let best = -1, size = Infinity;
  rows.forEach((r, i) => {
    if (r.start <= line && r.end >= line && r.end - r.start < size) { best = i; size = r.end - r.start; }
  });
  return best;
}

export const lineLabel = (start: number, end: number): string => (end > start ? say("selection.lines", start, end) : say("selection.line", start));

import raw from "@/data/preview.json";
import type { Certainty, Citation, Languages, Level } from "./types";

export interface PreviewPassage { name: string; start: number; end: number; levels: Record<Level, { simple: string; lines: { start: number; end: number; text: string; depth: number }[]; role: string; edge: { line: number; text: string }[] }> }
export interface Preview {
  sample: { name: string; files: number; lines: number; engine: string };
  files: { path: string; language: string; content: string; passages: PreviewPassage[] }[];
  steps: { name: string; path: string; line: number; stage: string; summary: string; certainty: Certainty; provenance: string; endpoint: string | null; depth: number }[];
  impact: { name: string; reached: { name: string; path: string; depth: number; certainty: Certainty; test: boolean }[]; endpoints: string[]; tests: string[] };
  ask: { question: string; content: string; citations: Citation[]; engine: string };
  languages: Languages;
}
/** Written by scripts/bake-preview.mjs from the bundled sample. Never edited by hand. */
export const preview = raw as unknown as Preview;

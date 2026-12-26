import { createElement, Fragment, type ReactNode } from "react";
import en from "@/messages/en.json";
import chosen from "@/messages/chosen.json"; // empty for English; scripts/build.mjs fills it for another language

export type Key = keyof typeof en;
const table: Record<string, string> = { ...en, ...Object.fromEntries(Object.entries(chosen as Record<string, string>).filter(([, v]) => v)) };

/** "{0}" is the first value, "{{" a brace. A language may put the values in another order. */
const parts = (key: Key): string[] => (table[key] ?? key).split(/(\{\{|\}\}|\{\d+\})/);

/** A text of the interface by its name in src/messages/en.json. A language that lacks it shows English. */
export const say = (key: Key, ...values: unknown[]): string => parts(key).map((p) => (p === "{{" ? "{" : p === "}}" ? "}" : /^\{\d+\}$/.test(p) ? String(values[Number(p.slice(1, -1))] ?? "") : p)).join("");

/** A single word that stands alone or is counted. Its English form is its name: "word:file" and "word:files" in the catalogue. */
export const word = (w: string): string => table[`word:${w}`] ?? w;

/** The same for a sentence that has links, numbers or marks inside it. */
export const rich = (key: Key, ...values: ReactNode[]): ReactNode => createElement(Fragment, null, ...parts(key).map((p) => (p === "{{" ? "{" : p === "}}" ? "}" : /^\{\d+\}$/.test(p) ? values[Number(p.slice(1, -1))] : p)));

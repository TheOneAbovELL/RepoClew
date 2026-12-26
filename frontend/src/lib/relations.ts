import { word } from "@/lib/say";
import type { Hue } from "./hues";

/**
 * The language of relationships. A colour names what a link touches, and boxes of that layer have the same one.
 * The head repeats it in a shape, for everyone who does not tell the colours apart. A broken line always and only means "inferred".
 */
export type Family = "requests" | "calls" | "data" | "shows" | "types" | "imports" | "setup" | "tests";
/** `filled` runs code, `double` crosses to another program or moment, `barred` ends at stored data, `hollow` is UML's "is a kind of", `open` only needs the other file. */
export type Head = "filled" | "double" | "barred" | "hollow" | "open" | "diamond" | "ring";
interface Relation { label: string; about: string; one: string; many: string; hue: Hue; head: Head; kinds: readonly string[] }

/** In the order in which strands lie beside each other and the key lists them: what happens at run time first, plain structure last. */
export const RELATIONS: Record<Family, Relation> = {
  requests: { label: word("Requests"), about: word("Sends a request, an event or work to another program or moment"), one: word("request"), many: word("requests"), hue: "violet", head: "double", kinds: ["requests", "publishes", "handles"] },
  calls: { label: word("Calls"), about: word("Runs code of the other side"), one: word("call"), many: word("calls"), hue: "blue", head: "filled", kinds: ["calls", "creates"] },
  data: { label: word("Data"), about: word("Reads or writes stored data, or is linked to it"), one: word("use of data"), many: word("uses of data"), hue: "teal", head: "barred", kinds: ["queries", "relates"] },
  shows: { label: word("Shows"), about: word("Draws the other as part of the screen"), one: word("part shown"), many: word("parts shown"), hue: "rose", head: "filled", kinds: ["renders"] },
  setup: { label: word("Set-up"), about: word("Configures the other, or runs before it as a check"), one: word("set-up"), many: word("set-ups"), hue: "orange", head: "diamond", kinds: ["configures", "guards"] },
  tests: { label: word("Tests"), about: word("Checks the other"), one: word("test"), many: word("tests"), hue: "green", head: "ring", kinds: ["tests"] },
  types: { label: word("Types"), about: word("Extends, implements or mentions a type of the other"), one: word("type link"), many: word("type links"), hue: "slate", head: "hollow", kinds: ["inherits", "implements", "overrides", "references"] },
  imports: { label: word("Imports"), about: word("Needs the other file. Nothing is said yet about what it does with it"), one: word("import"), many: word("imports"), hue: "slate", head: "open", kinds: ["imports", "external"] },
};
export const FAMILIES = Object.keys(RELATIONS) as Family[];
const OF = new Map(FAMILIES.flatMap((f) => RELATIONS[f].kinds.map((k): [string, Family] => [k, f])));
export const familyOf = (kind: string): Family => OF.get(kind) ?? "imports";

/** What a link is made of, by family. An import beside a call says nothing new: it is how the call became possible, so it is told only where it stands alone. */
export function strandsOf(kinds: Record<string, number>): { family: Family; count: number }[] {
  const sum = new Map<Family, number>();
  for (const [k, n] of Object.entries(kinds)) if (n > 0) sum.set(familyOf(k), (sum.get(familyOf(k)) ?? 0) + n);
  if (sum.size > 1) sum.delete("imports");
  return FAMILIES.filter((f) => sum.has(f)).map((family) => ({ family, count: sum.get(family)! }));
}
/** The one that says most, where there is room for one only: something that happens before something that is only mentioned. */
export const strongestOf = (strands: { family: Family; count: number }[]) => [...strands].sort((a, b) => Number(RELATIONS[a.family].hue === "slate") - Number(RELATIONS[b.family].hue === "slate") || b.count - a.count)[0]!;
export const wordsOf = (family: Family, n: number): string => `${n.toLocaleString("en-US")} ${n === 1 ? RELATIONS[family].one : RELATIONS[family].many}`;

/** How often each family occurs, in the order of the key. */
export function countFamilies(links: Iterable<Record<string, number>>): { family: Family; count: number }[] {
  const all = new Map<Family, number>();
  for (const kinds of links) for (const s of strandsOf(kinds)) all.set(s.family, (all.get(s.family) ?? 0) + 1);
  return FAMILIES.filter((f) => all.has(f)).map((family) => ({ family, count: all.get(family)! }));
}

/** Layers as the server names them. The colour is that of the links that lead there. */
const LAYER: Record<string, Hue> = { Interface: "rose", API: "violet", Feature: "blue", Logic: "blue", Data: "teal", Infrastructure: "orange", Tests: "green" };
export const hueOfLayer = (layer: string): Hue => LAYER[layer] ?? "slate";
/** Stages of an execution flow, such as "API request", "Database" or "Service (Stripe)". */
export const layerOfStage = (stage: string): string => (/^(interface|screen|button|user)/i.test(stage) ? "Interface" : /api|request|endpoint|route|queue|event/i.test(stage) ? "API" : /data|model|table|stor/i.test(stage) ? "Data" : /service|outside|external/i.test(stage) ? "External" : /test/i.test(stage) ? "Tests" : /config|check|guard|middleware/i.test(stage) ? "Infrastructure" : "Logic");

import { say } from "@/lib/say";
import { repoHref } from "./links";
import type { FileSymbol, Overview, ProgramFlow } from "./types";

export interface Lead { id: string; question: string; /** The view that answers it. */ answer: string; href?: string; /** Code to open, with the side that answers it. */ open?: { path: string; start: number; end: number } }

/** A flow is named “what it does: how it is reached”. The two halves are shown apart. */
export function titleOf(f: Pick<ProgramFlow, "name" | "kind">): { name: string; rest: string } {
  const cut = f.kind === "start" ? f.name.indexOf(": ") : f.name.lastIndexOf(": ");
  if (cut < 0) return { name: f.name, rest: "" };
  const [a, b] = [f.name.slice(0, cut), f.name.slice(cut + 2)];
  return f.kind === "start" ? { name: b, rest: a } : { name: a, rest: b }; // For the start of a program, the file comes first.
}
/** Every program has these. What it is for shows elsewhere. */
const PLUMBING = /log-?in|log-?out|sign-?(in|up|out)|regist|auth|token|password|health|session/i;
/** The flow that teaches most: one that changes something, reached from outside. */
export function mainFlow(flows: readonly ProgramFlow[]): ProgramFlow | undefined {
  const own = flows.filter((f) => f.symbol.id && !f.beside), changes = (f: ProgramFlow) => f.kind === "action" || f.addresses.some((a) => /^(POST|PUT|PATCH)$/.test(a.method));
  return own.find((f) => f.kind === "endpoint" && changes(f) && !PLUMBING.test(f.name)) ?? own.find((f) => changes(f) && !PLUMBING.test(f.name)) ?? own.find((f) => f.kind !== "start") ?? own[0];
}

/** A few questions about this repository, in the order in which the answers build on each other. Only questions that a view can answer. */
export function leads(repo: string, ov: Pick<Overview, "entry_points" | "key_files" | "counts">, flows: readonly ProgramFlow[]): Lead[] {
  const out: Lead[] = [], main = mainFlow(flows), fn = main?.symbol;
  if (ov.entry_points?.length) out.push({ id: "start", question: say("discover.how-does-it-start"), answer: say("discover.execution-flow"), href: repoHref("architecture", repo, { view: "flow", show: "start" }) });
  if (main && fn?.id) {
    out.push({ id: "flow", question: say("discover.what-happens-in", titleOf(main).name), answer: say("discover.execution-flow"), href: repoHref("architecture", repo, { view: "flow", symbol: fn.id }) });
    out.push({ id: "behaviour", question: say("discover.what-does-need-and-what-can", fn.name), answer: say("discover.the-code-with-what-it-does"), open: { path: fn.path!, start: fn.start!, end: fn.end! } });
  }
  const file = ov.key_files?.find((f) => !/test/i.test(f.path));
  if (file) out.push({ id: "impact", question: say("discover.what-relies-on", file.path), answer: say("discover.the-map"), href: repoHref("architecture", repo, { view: "map", show: file.path }) });
  if (ov.counts?.models) out.push({ id: "data", question: say("discover.what-does-it-store-and-how"), answer: "Data", href: repoHref("architecture", repo, { view: "data" }) });
  return out.slice(0, 5);
}

/** Questions for the assistant. They name what is really there, and nothing is offered that the repository has no answer to. */
export function questions(ov: Partial<Overview>, flows: readonly ProgramFlow[], subject?: string): string[] {
  if (subject) return [say("discover.what-does-do", subject), say("discover.what-uses", subject), say("discover.what-happens-if-i-change", subject)];
  const main = mainFlow(flows);
  return [say("discover.what-does-this-repository-do"), main && say("discover.what-happens-when-runs", main.symbol.name), ov.entry_points?.length && say("discover.where-does-the-program-start"), ov.counts?.endpoints && say("discover.which-endpoints-are-there"), ov.counts?.models && say("discover.what-data-is-stored")].filter((x): x is string => !!x).slice(0, 4);
}

/** The function of a file to read first: one that answers requests, otherwise the largest that is explained by its author. */
export function firstFunction(symbols: readonly FileSymbol[], endpoints: readonly { symbol_id: number | null }[]): FileSymbol | undefined {
  const own = symbols.filter((s) => /function|method/.test(s.kind) && s.name.length > 1 && !s.name.startsWith("__")), served = new Set(endpoints.map((e) => e.symbol_id));
  return own.filter((s) => served.has(s.id)).sort((a, b) => b.end - b.start - (a.end - a.start))[0] ?? own.sort((a, b) => Number(!!b.summary) - Number(!!a.summary) || b.end - b.start - (a.end - a.start))[0];
}

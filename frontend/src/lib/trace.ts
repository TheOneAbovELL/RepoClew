import { say } from "@/lib/say";
import type { Certainty, Trace, TraceNode } from "./types";

export interface TraceStep { node: TraceNode; /** How the value got here from the step it belongs to. Empty for the first one. */ how: string; certainty: Certainty; from: number; depth: number }

/** The steps in reading order: along one way to its end, then the next one. Backwards, each step is where the one before it comes from. */
export function traceSteps(d: Pick<Trace, "nodes" | "edges" | "direction">): TraceStep[] {
  const back = d.direction === "backward", nodes = new Map(d.nodes.map((n) => [n.id, n])), next = new Map<string, { to: string; how: string; certainty: Certainty }[]>();
  for (const e of d.edges) {
    const [a, b] = back ? [e.target, e.source] : [e.source, e.target];
    next.set(a, [...(next.get(a) ?? []), { to: b, how: e.how, certainty: e.certainty }]);
  }
  const out: TraceStep[] = [], seen = new Set<string>();
  const walk = (id: string, how: string, certainty: Certainty, from: number, depth: number) => {
    const stack = [{ id, how, certainty, from, depth }];
    while (stack.length) {
      const s = stack.pop()!, node = nodes.get(s.id);
      if (!node || seen.has(s.id)) continue;
      seen.add(s.id);
      const at = out.push({ node, how: s.how, certainty: s.certainty, from: s.from, depth: s.depth }) - 1;
      const ways = (next.get(s.id) ?? []).filter((w) => !seen.has(w.to));
      for (const w of [...ways].reverse()) stack.push({ id: w.to, how: w.how, certainty: w.certainty, from: at, depth: s.depth + (ways.length > 1 ? 1 : 0) });
    }
  };
  for (const n of d.nodes) if (!seen.has(n.id)) walk(n.id, "", n.certainty, -1, 0);
  return out;
}

const SINK: Record<string, string> = { database: say("trace.reaches-the-database"), network: say("trace.is-sent-over-the-network"), response: say("trace.becomes-part-of-the-answer"), file: say("trace.reaches-a-file"), process: say("trace.reaches-another-program"), page: say("trace.is-shown-on-a-page") };
const SOURCE: Record<string, string> = { request: "Arrives with a web request", form: "Comes from a form", input: "Is typed or passed in when the program runs", environment: "Comes from an environment variable", file: "Is read from a file", database: "Is read from the database", network: "Arrives over the network" };
const FORWARD: Record<string, string> = { assigned: say("trace.is-put-in"), passed: say("trace.is-handed-over"), returned: say("trace.is-given-back"), stored: say("trace.is-kept"), transformed: say("trace.is-changed") };
const BACKWARD: Record<string, string> = { assigned: say("trace.was-set-here"), passed: say("trace.was-handed-over-by-the-caller"), returned: say("trace.was-given-back-by-this"), stored: say("trace.was-kept-here"), transformed: say("trace.was-made-from-this") };
/** Where the value ends up, or where it began: one entry for each kind of place, with the steps that show it. */
export function endsOf(steps: readonly TraceStep[], direction: "forward" | "backward"): { kind: string; words: string; steps: number[] }[] {
  const out = new Map<string, { kind: string; words: string; steps: number[] }>();
  steps.forEach(({ node: n }, i) => {
    const kind = direction === "forward" ? n.sink : n.source;
    if (!kind) return;
    const e = out.get(kind) ?? { kind, words: direction === "forward" ? sinkWords(kind) : sourceWords(kind), steps: [] };
    e.steps.push(i);
    out.set(kind, e);
  });
  return [...out.values()];
}
export const sinkWords = (kind: string): string => SINK[kind] ?? say("trace.leaves-the-program");
export const sourceWords = (kind: string): string => SOURCE[kind] ?? say("trace.comes-from-outside");

/** What happens to the value at a step, in a few words. */
export function stepWords(s: TraceStep, direction: "forward" | "backward"): string {
  const n = s.node;
  if (n.sink) return sinkWords(n.sink);
  if (n.source) return sourceWords(n.source);
  if (!s.how) return "Start";
  if (direction === "backward") return s.how === "passed" && n.role === "parameter" ? say("trace.arrived-as-a-parameter") : (n.role === "parameter" ? say("trace.arrived-as-a-parameter") : BACKWARD[s.how] ?? s.how);
  if (n.role === "condition") return say("trace.decides-what-happens-next");
  if (n.role === "parameter") return n.name ? say("trace.arrives-as", n.name) : say("trace.arrives-as-a-parameter");
  if (s.how === "transformed" && n.change) return say("trace.is-changed-2", n.change);
  if (s.how === "assigned" && n.name) return say("trace.is-put-in-2", n.name);
  return FORWARD[s.how] ?? s.how;
}

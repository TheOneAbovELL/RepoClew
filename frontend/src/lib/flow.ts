import type { Flow, FlowNode, SymbolRef } from "./types";

export interface Later { node: FlowNode; by: SymbolRef }

/** Splits an operation by time: what runs before the handler, the operation itself, and work that it only sets going. */
export function arrange(flow: Pick<Flow, "root" | "guards">): { root: FlowNode; before: FlowNode[]; later: Later[] } {
  const guards = new Set((flow.guards ?? []).map((g) => g.symbol.id).filter((id) => id !== undefined)), before: FlowNode[] = [], later: Later[] = [];
  const now = (n: FlowNode, top: boolean): FlowNode => {
    const children: FlowNode[] = [];
    for (const c of n.children) {
      if (c.later) later.push({ node: { ...now(c, false), later: false }, by: n.symbol });
      else if (top && c.state === "framework" && guards.has(c.symbol.id)) before.push(now(c, false));
      else children.push(now(c, false));
    }
    return { ...n, children };
  };
  const root = now(flow.root, true);
  return { root, before, later };
}
export const stepsIn = (n: FlowNode): number => n.children.reduce((sum, c) => sum + 1 + stepsIn(c), 0);

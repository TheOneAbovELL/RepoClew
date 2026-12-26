/** Which boxes of a large graph to draw first: those with the most lines, and always the ones that are asked for. */
export function mostConnected<T extends { id: string; focus?: boolean }>(nodes: readonly T[], edges: readonly { source: string; target: string }[], limit: number, keep: ReadonlySet<string> = new Set()): T[] {
  if (nodes.length <= limit) return [...nodes];
  const lines = new Map<string, number>();
  for (const e of edges) for (const id of [e.source, e.target]) lines.set(id, (lines.get(id) ?? 0) + 1);
  const must = nodes.filter((n) => n.focus || keep.has(n.id)), chosen = new Set(must.map((n) => n.id));
  const rest = nodes.filter((n) => !chosen.has(n.id)).map((n, i) => ({ n, i })).sort((a, b) => (lines.get(b.n.id) ?? 0) - (lines.get(a.n.id) ?? 0) || a.i - b.i);
  for (const { n } of rest.slice(0, Math.max(0, limit - must.length))) chosen.add(n.id);
  return nodes.filter((n) => chosen.has(n.id));
}

/** The part of a line that differs from another one, so that it can be marked. Whole words, never half of one. */
export function difference(before: string, after: string): { before: [string, string, string]; after: [string, string, string] } {
  const a = before.split(/(\W)/), b = after.split(/(\W)/);
  let head = 0, tail = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head += 1;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail += 1;
  const cut = (x: string[]): [string, string, string] => [x.slice(0, head).join(""), x.slice(head, x.length - tail).join(""), x.slice(x.length - tail).join("")];
  return { before: cut(a), after: cut(b) };
}

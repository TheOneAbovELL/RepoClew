"use client";
import { say } from "@/lib/say";
import { useMemo } from "react";
import { Graph, type GEdge, type GNode } from "@/components/graph/graph";
import { LayerTile } from "@/components/ui/glyph";
import { useMedia } from "@/lib/hooks";
import type { Chapter, MapData } from "@/lib/types";

const PARTS = 9;
const kindOf = (carries: string) => (/\brequest\b|\bJSON\b|^(GET|POST|PUT|PATCH|DELETE)\b/i.test(carries) ? "requests" : /\brecord\b|\brow\b|\bstored\b/i.test(carries) ? "queries" : /\bevent\b|\bmessage\b/i.test(carries) ? "publishes" : "calls");
const brief = (s: string) => (/^nothing\b/i.test(s) ? "" : s.length > 30 ? `${s.slice(0, 29).replace(/[\s,]+\S*$/, "")}…` : s);

/** How many links the longest way has. A long chain is read from top to bottom: sideways it would shrink to specks. */
export function longest(edges: readonly Pick<GEdge, "source" | "target">[]): number {
  const next = new Map<string, string[]>();
  for (const e of edges) next.set(e.source, [...(next.get(e.source) ?? []), e.target]);
  const walk = (k: string, seen: ReadonlySet<string>): number => Math.max(0, ...(next.get(k) ?? []).filter((t) => !seen.has(t)).map((t) => 1 + walk(t, new Set([...seen, t]))));
  return Math.max(0, ...[...next.keys()].map((k) => walk(k, new Set([k]))));
}

/** Whether a chapter speaks about parts that are linked. Otherwise the map itself shows more. */
export const hasDiagram = (c: Chapter): boolean => c.journey.some((j) => j.from !== j.to);

/** Only what the chapter speaks about, large enough to read, with what travels written on each line. */
export function LessonDiagram({ c, map, chosen, pair, choose, small }: { c: Chapter; map: MapData; chosen: string | null; /** The ends of the connection that is looked at. */ pair: string[] | null; choose: (key: string | null) => void; small: boolean }) {
  const { nodes, edges } = useMemo(() => {
    const known = new Map(map.nodes.map((n) => [n.key, n])), about = new Map(c.components.map((x) => [x.key, x])), keys = [...new Set(c.journey.flatMap((j) => [j.from, j.to]))].slice(0, PARTS);
    const nodes: GNode[] = keys.map((key) => {
      const n = known.get(key), part = about.get(key), plain = key.replace(/^\w+:/, ""), name = part?.name ?? n?.label ?? plain.split(/[/#]/).filter(Boolean).at(-1) ?? key, layer = key.startsWith("outside:") ? "External" : n?.layer ?? "", folder = plain.includes("/") ? plain.slice(0, plain.lastIndexOf("/")) : "";
      return { id: key, width: small ? 196 : 236, height: part?.job ? 96 : 62, label: `${name}${part?.job ? `: ${part.job}` : ""}`, layer, quiet: layer === "External",
        body: <div className="flex h-full items-center gap-3 px-3"><LayerTile layer={layer} path={n?.kind === "file" || /\.\w+$/.test(plain) ? plain : undefined} kind={n?.kind} className="size-8 shrink-0" /><span className="min-w-0"><span className="block truncate text-[0.8125rem] font-semibold">{name}</span>{part?.job ? <span className="line-clamp-3 text-2xs text-muted">{part.job}</span> : <span className="block truncate text-2xs text-muted">{folder || (key.startsWith("outside:") ? say("diagram.outside-service") : say("diagram.top-folder"))}</span>}</span></div> };
    });
    const there = new Set(keys), seen = new Map<string, GEdge>();
    for (const j of c.journey) if (there.has(j.from) && there.has(j.to) && j.from !== j.to && !seen.has(`${j.from}\n${j.to}`)) seen.set(`${j.from}\n${j.to}`, { source: j.from, target: j.to, kind: kindOf(j.carries), label: pair ? (pair[0] === j.from && pair[1] === j.to ? brief(j.carries) : "") : brief(j.carries), certainty: j.certainty === "inferred" ? "inferred" : "verified" });
    return { nodes, edges: [...seen.values()] };
  }, [c, map, pair, small]);
  const down = useMemo(() => small || longest(edges) > 2, [edges, small]);
  // Below this width the chapter lies under the diagram, which then has too little room to show everything at once.
  const stacked = useMedia("(max-width: 1023px)");
  return <div data-testid="lesson-diagram" className="absolute inset-0"><Graph nodes={nodes} edges={edges} selected={chosen} onSelect={choose} down={down} label={say("diagram.parts", c.title, nodes.length)} nodeTestid="lesson-node" minZoom={0.3} readable={stacked ? 0.72 : undefined} /></div>;
}

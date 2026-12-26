"use client";
import { rich, say } from "@/lib/say";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo } from "react";
import { RelationMark } from "@/components/graph/cable";
import { arrangeGraph, Graph, type GEdge, type GNode } from "@/components/graph/graph";
import { LayerTile } from "@/components/ui/glyph";
import { num, plural } from "@/lib/format";
import { hueVar } from "@/lib/hues";
import { useMedia, useRepoData } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { FAMILIES, familyOf, hueOfLayer, RELATIONS } from "@/lib/relations";
import type { Architecture, Overview } from "@/lib/types";
import { Section } from "./shell";

const WIDTH = 214, HEIGHT = 80;

/** The layers of the system and what runs between them, in the same language as the map. Left out when there are fewer than two parts that are linked. */
export function SystemView({ repo, ov }: { repo: string; ov: Overview }) {
  const q = useRepoData<Architecture>(repo, "architecture", { view: "system" }), d = q.data, router = useRouter(), down = useMedia("(max-width: 767px)");
  const { nodes, edges } = useMemo(() => {
    const nodes: GNode[] = (d?.nodes ?? []).map((n) => ({ id: n.id, label: `${n.label}, ${n.type === "external" ? "outside service" : "layer"}`, width: WIDTH, height: HEIGHT, layer: n.layer, quiet: n.type === "external", body: (
      <div className="flex h-full items-center gap-3 px-3"><LayerTile layer={n.layer} className="size-9.5" /><div className="min-w-0"><p className="truncate text-sm font-semibold">{n.label}</p><p className="line-clamp-2 text-2xs leading-snug text-muted">{n.type === "external" ? n.detail.replace(/^Outside service: /, "Outside service for ") : n.detail || (n.label === "Feature" ? say("system-view.folders-that-hold-one-feature-each") : "")}</p></div></div>
    ) }));
    const edges: GEdge[] = (d?.edges ?? []).map((e) => ({ source: e.source, target: e.target, kind: e.kind, certainty: e.certainty, count: Number(/^\d+/.exec(e.label)?.[0] ?? 1) }));
    return { nodes, edges };
  }, [d]);
  const size = useMemo(() => { const at = [...arrangeGraph(nodes, edges, down).at.values()]; return { width: Math.max(0, ...at.map((p) => p.x + WIDTH)), height: Math.max(0, ...at.map((p) => p.y + HEIGHT)) }; }, [nodes, edges, down]);
  if (!d || !edges.length) return null;
  const families = FAMILIES.filter((f) => edges.some((e) => familyOf(e.kind) === f)), room = down ? 340 : 1040;
  return (
    <Section title={say("system-view.how-it-fits-together")} testid="repo-system" fold="system" aside={<Link className="underline underline-offset-3" href={repoHref("architecture", repo)}>{say("system-view.open-the-map")}</Link>}>
      <div className="sheet">
        <div className="relative bg-[radial-gradient(var(--border)_1px,transparent_1px)] bg-size-[20px_20px]" style={{ height: Math.min(520, Math.max(150, size.height * Math.min(1, room / Math.max(1, size.width)) + 44)) }}>
          <Graph still nodes={nodes} edges={edges} down={down} label={say("system-view.layers-of-the-system")} nodeTestid="system-node" onSelect={(id) => id && router.push(repoHref("architecture", repo))} />
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-line bg-panel px-4 py-2.5 text-xs text-muted">{families.map((f) => <span key={f} className="flex items-center gap-2"><RelationMark family={f} />{RELATIONS[f].label}</span>)}<span className="ml-auto">{say("system-view.solid-is-proven-broken-is-a")}</span></div>
        <Layers ov={ov} />
      </div>
    </Section>
  );
}

/** Where the code is: the share of each layer in all lines. */
function Layers({ ov }: { ov: Overview }) {
  const sum = new Map<string, { lines: number; files: number }>();
  for (const m of ov.modules) { const x = sum.get(m.layer) ?? { lines: 0, files: 0 }; sum.set(m.layer, { lines: x.lines + m.lines, files: x.files + m.files }); }
  const list = [...sum].filter(([, x]) => x.lines > 0).sort((a, b) => b[1].lines - a[1].lines), all = list.reduce((n, [, x]) => n + x.lines, 0);
  if (list.length < 2) return null;
  return (
    <div className="border-t border-line px-4 py-4" data-testid="repo-layers">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={list.map(([l, x]) => `${l} ${Math.round((x.lines / all) * 100)}%`).join(", ")}>{list.map(([l, x]) => <span key={l} title={say("system-view.lines", l, num(x.lines))} style={{ width: `${(x.lines / all) * 100}%`, minWidth: 4, background: hueVar(hueOfLayer(l)), opacity: hueOfLayer(l) === "slate" ? 0.5 : 1 }} />)}</div>
      <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-xs">{list.map(([l, x]) => <li key={l} className="flex items-center gap-2"><LayerTile layer={l} className="size-6 rounded-md [&_svg]:size-3.5" /><span><span className="font-medium">{l}</span> <span className="text-muted tabular-nums">{rich("system-view.lines-in", num(x.lines), plural(x.files, "file"))}</span></span></li>)}</ul>
    </div>
  );
}

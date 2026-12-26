"use client";
import { say } from "@/lib/say";
import dagre from "@dagrejs/dagre";
import { Background, BackgroundVariant, Controls, Handle, Position, ReactFlow, useReactFlow, useViewportStore, type Edge, type Node, type NodeProps, Panel } from "@xyflow/react";
import { memo, useEffect, useMemo, useState, type ReactNode } from "react";
import { layerCard } from "@/components/ui/glyph";
import { cableOf, labelAt, lanesOf, placeLabels, portsOf, type Point, type Stop } from "@/lib/cables";
import { cx } from "@/lib/cx";
import { symbolProps } from "@/components/ui/symbol-menu";
import { KINDS } from "@/lib/format";
import { countFamilies, familyOf, RELATIONS, strandsOf, type Family } from "@/lib/relations";
import type { Certainty, SymbolRef } from "@/lib/types";
import { CABLES, RelationKey, type CableData } from "./cable";

export interface GNode { id: string; width: number; height: number; body: ReactNode; label: string; /** Gives the box its colour. */ layer: string; /** Outside, or not certain. */ quiet?: boolean; onHover?: (on: boolean) => void; symbol?: Partial<SymbolRef> }
export interface GEdge { source: string; target: string; kind: string; /** How many links it stands for. */ count?: number; /** Words of its own. Without them, the kind is written on it where there is room. */ label?: string; certainty?: Certainty }
type Data = { body: ReactNode; layer: string; quiet: boolean; faded: boolean; down: boolean; testid: string; onHover?: (on: boolean) => void; symbol?: Partial<SymbolRef> };

const Box = memo(function Box({ data, selected }: NodeProps<Node<Data>>) {
  return (
    <div data-testid={data.testid} {...symbolProps(data.symbol)} onMouseEnter={() => data.onHover?.(true)} onMouseLeave={() => data.onHover?.(false)}
      style={selected ? undefined : layerCard(data.layer)} className={cx("h-full w-full overflow-hidden rounded-xl border text-left transition-[opacity,box-shadow,border-color] duration-200", data.faded && "opacity-25", data.quiet ? "border-dashed" : "shadow-key hover:shadow-sheet", selected && "border-marker-text bg-raised shadow-[0_0_0_4px_var(--marker-soft)]")}>
      <Handle type="target" position={data.down ? Position.Top : Position.Left} isConnectable={false} />
      {data.body}
      <Handle type="source" position={data.down ? Position.Bottom : Position.Right} isConnectable={false} />
    </div>
  );
});
const TYPES = { box: Box };
const FIT = { padding: { top: "56px", right: "32px", bottom: "72px", left: "60px" }, maxZoom: 1.1 } as const, STILL = { padding: { top: "20px", right: "34px", bottom: "20px", left: "22px" }, maxZoom: 1 } as const, SNUG = { padding: { top: "24px", right: "18px", bottom: "64px", left: "18px" }, maxZoom: 1.1 } as const;

export function layout(nodes: Pick<GNode, "id" | "width" | "height">[], edges: Pick<GEdge, "source" | "target" | "label">[], down: boolean): Map<string, Point> { return arrangeGraph(nodes, edges, down).at; }
/** Where the boxes lie, and the ways of the lines around them, in the order of `edges`. */
export function arrangeGraph(nodes: Pick<GNode, "id" | "width" | "height">[], edges: Pick<GEdge, "source" | "target" | "label">[], down: boolean, tight = false): { at: Map<string, Point>; ways: Stop[][] } {
  const g = new dagre.graphlib.Graph({ multigraph: true });
  g.setGraph({ edgesep: 16, rankdir: down ? "TB" : "LR", nodesep: down ? 28 : 22, ranksep: down ? 64 : edges.length > WORDS ? 78 : 132, marginx: 8, marginy: 8 });
  g.setDefaultEdgeLabel(() => ({}));
  const linked = new Set(edges.filter((e) => e.source !== e.target).flatMap((e) => [e.source, e.target])), alone = nodes.filter((n) => !linked.has(n.id));
  for (const n of nodes) if (linked.has(n.id)) g.setNode(n.id, { width: n.width, height: n.height });
  edges.forEach((e, i) => { if (e.source !== e.target) g.setEdge(e.source, e.target, { width: tight || !e.label ? 0 : e.label.length * 6 + 30, height: e.label ? 18 : 0 }, String(i)); });
  dagre.layout(g);
  const at = new Map(nodes.filter((n) => linked.has(n.id)).map((n) => { const p = g.node(n.id); return [n.id, { x: p.x - n.width / 2, y: p.y - n.height / 2 }]; }));
  const known = new Map(nodes.map((n) => [n.id, n])), rectOf = (id: string) => ({ ...at.get(id)!, width: known.get(id)!.width, height: known.get(id)!.height }), rects = nodes.filter((n) => linked.has(n.id)).map((n) => ({ ...at.get(n.id)!, width: n.width, height: n.height })), ways = edges.map((e, i) => (e.source === e.target ? [] : lanesOf(g.edge(e.source, e.target, String(i)).points ?? [], rects, down, [rectOf(e.source), rectOf(e.target)], 9 + (i % 2) * 5)));
  // Boxes without lines would form one endless column. They go into a block below the rest, about as wide as it is.
  const size = linked.size ? g.graph() : {}, wide = Math.max(size.width ?? 0, Math.sqrt(alone.reduce((a, n) => a + (n.width + 18) * (n.height + 18), 0) * 1.7));
  let x = 8, y = linked.size ? (size.height ?? 0) + 40 : 8, row = 0;
  for (const n of alone) {
    if (x > 8 && x + n.width > wide) { x = 8; y += row + 18; row = 0; }
    at.set(n.id, { x, y });
    x += n.width + 18;
    row = Math.max(row, n.height);
  }
  return { at, ways };
}

/** Few enough lines to write on each of them what it is. */
const WORDS = 9;

/** Boxes and cables, laid out automatically. `still` is a picture inside a page: it does not move, and scrolling goes on over it. */
export function Graph({ nodes, edges, down = false, selected, onSelect, label, nodeTestid = "arch-node", minZoom = 0.25, still, readable, tight, snug }: {
  nodes: GNode[]; edges: GEdge[]; down?: boolean; selected?: string | null; onSelect: (id: string | null) => void; label: string; nodeTestid?: string; minZoom?: number; still?: boolean;
  /** Never drawn smaller than this, so that the names can be read. The drawing starts at its top left and the rest is a drag away. */ readable?: number;
  /** Keeps no room for the words on the lines, so that the boxes stand closer. */ tight?: boolean;
  /** A narrow place with room above and below: hardly any margin at the sides, so that the names stay large. */ snug?: boolean;
}) {
  const [only, setOnly] = useState<Family | null>(null), [over, setOver] = useState<Family | null>(null), [line, setLine] = useState<string | null>(null);
  const families = useMemo(() => countFamilies(edges.map((e) => ({ [e.kind]: e.count ?? 1 }))), [edges]), family = over ?? (families.some((f) => f.family === only) ? only : null);
  const lit = useMemo(() => (family ? new Set(edges.filter((e) => familyOf(e.kind) === family).flatMap((e) => [e.source, e.target])) : selected ? new Set([selected, ...edges.filter((e) => e.source === selected || e.target === selected).flatMap((e) => [e.source, e.target])]) : null), [edges, family, selected]);
  const { at: places, ways } = useMemo(() => arrangeGraph(nodes, edges, down, tight), [nodes, edges, down, tight]);
  const flowNodes: Node<Data>[] = useMemo(() => nodes.map((n) => ({ id: n.id, type: "box", position: places.get(n.id)!, width: n.width, height: n.height, selected: n.id === selected, ariaLabel: n.label, data: { body: n.body, layer: n.layer, quiet: !!n.quiet, faded: !!lit && !lit.has(n.id), down, testid: nodeTestid, onHover: n.onHover, symbol: n.symbol } })), [nodes, places, selected, down, nodeTestid, lit]);
  const ports = useMemo(() => { const size = new Map(nodes.map((n) => [n.id, { ...places.get(n.id)!, width: n.width, height: n.height }])), names = new Map(nodes.map((n) => [n.id, n.label.split(",")[0]!])); const links = edges.map((e, i) => ({ ...e, via: ways[i] })), at = portsOf(links, size, down), count = (key: "source" | "target", id: string) => edges.filter((x) => x[key] === id).length;
    const spots = placeLabels(links.map((l, i) => ({ curve: cableOf(l, at[i]!, size, down), at: labelAt(count("source", l.source), count("target", l.target)), width: 34 + (l.label || l.count ? (l.label?.length ?? 12) * 6.6 : 36) })), [...size.values()]);
    return { at, spots, names }; }, [nodes, edges, places, ways, down]);
  const flowEdges: Edge<CableData>[] = useMemo(() => edges.map((e, i) => {
    const own = familyOf(e.kind), near = line === `${i}` || (family ? own === family : !!selected && (e.source === selected || e.target === selected)), quiet = !near && !!(family || selected), certainty = e.certainty ?? "verified";
    return {
      id: `${i}`, source: e.source, target: e.target, type: "cable", focusable: false, zIndex: near ? 5 : 0,
      data: { strands: strandsOf({ [e.kind]: e.count ?? 1 }), certainty, down, ...ports.at[i]!, via: ways[i], at: ports.spots[i]!, lit: near, quiet, label: e.label || near || edges.length <= WORDS ? "words" : "none", text: e.label || (e.count ? undefined : RELATIONS[own].label.toLowerCase()), said: `${ports.names.get(e.source)} ${KINDS[e.kind] ?? e.kind} ${ports.names.get(e.target)}, ${certainty}` },
    };
  }), [edges, selected, down, family, line, ports, ways]);
  return (
    <>
    <ReactFlow aria-label={label} nodes={flowNodes} edges={flowEdges} nodeTypes={TYPES} edgeTypes={CABLES} fitView={!readable} fitViewOptions={still ? STILL : snug ? SNUG : FIT} {...(still ? { panOnDrag: false, zoomOnScroll: false, zoomOnPinch: false, zoomOnDoubleClick: false, preventScrolling: false } : {})} onlyRenderVisibleElements={nodes.length > 100} minZoom={minZoom} maxZoom={2} nodesDraggable={false} nodesConnectable={false} edgesFocusable={false} deleteKeyCode={null} selectionKeyCode={null} multiSelectionKeyCode={null}
      onNodeClick={(_, n) => onSelect(n.id)} onPaneClick={() => onSelect(null)} onEdgeMouseEnter={(_, e) => setLine(e.id)} onEdgeMouseLeave={() => setLine(null)}
      onNodesChange={(changes) => { for (const c of changes) if (c.type === "select" && c.selected) onSelect(c.id); }}>
      {readable ? <FromTop on={nodes} places={places} least={readable} /> : <Fit on={nodes} still={still} snug={snug} />}
      {!still && <><Background variant={BackgroundVariant.Dots} gap={24} size={1.25} color="var(--border)" /><Controls showInteractive={false} position="bottom-left" /></>}
    </ReactFlow>
    {!still && <RelationKey list={families} only={only} onOnly={setOnly} onOver={setOver} inferred={edges.some((e) => e.certainty === "inferred")} />}
    </>
  );
}

/** Shows the drawing as large as fits the width but never smaller than `least`. What does not fit starts at its left and top. */
function FromTop({ on, places, least }: { on: GNode[]; places: Map<string, Point>; least: number }) {
  const { setViewport } = useReactFlow(), width = useViewportStore((s) => s.width), height = useViewportStore((s) => s.height), [more, setMore] = useState(false);
  useEffect(() => {
    if (!width || !on.length) return;
    const t = requestAnimationFrame(() => {
      const left = Math.min(...on.map((n) => places.get(n.id)!.x)), right = Math.max(...on.map((n) => places.get(n.id)!.x + n.width)), top = Math.min(...on.map((n) => places.get(n.id)!.y));
      const zoom = Math.max(least, Math.min(1, (width - 32) / (right - left))), bottom = Math.max(...on.map((n) => places.get(n.id)!.y + n.height));
      // A small drawing on a wide screen stands in the middle of it, not against its upper edge.
      const spare = width >= 700 && (bottom - top) * zoom < height - 112;
      setMore((right - left) * zoom > width - 32 || (bottom - top) * zoom > height - 112); // Said, because a cut edge can pass for the end.
      void setViewport({ zoom, x: (right - left) * zoom > width - 32 ? 24 - left * zoom : width / 2 - ((left + right) / 2) * zoom, y: spare ? height / 2 - ((top + bottom) / 2) * zoom : 56 - top * zoom });
    });
    return () => cancelAnimationFrame(t);
  }, [on, places, least, width, height, setViewport]);
  return more ? <Panel position="top-right" className="pointer-events-none rounded-md border border-line bg-bg px-2.5 py-1 text-xs text-muted shadow-key">{say("graph.drag-to-see-the-rest")}</Panel> : null;
}

/** Fits the view again when another set of boxes is shown. */
function Fit({ on, still, snug }: { on: unknown; still?: boolean; snug?: boolean }) {
  const { fitView } = useReactFlow();
  useEffect(() => { const t = requestAnimationFrame(() => void fitView(still ? STILL : snug ? SNUG : FIT)); return () => cancelAnimationFrame(t); }, [on, still, snug, fitView]);
  return null;
}

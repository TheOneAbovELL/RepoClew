"use client";
/** The map as boxes inside boxes. Its behaviour (open in place, the rest faded for a selection) follows CodeArchy (MIT), see THIRD_PARTY_NOTICES.md. */
import { say } from "@/lib/say";
import { Background, BackgroundVariant, Controls, Handle, Position, ReactFlow, useReactFlow, useViewportStore, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Minus, Plus, RefreshCcw } from "lucide-react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import { CABLES, type CableData } from "@/components/graph/cable";
import { layerCard, LayerTile } from "@/components/ui/glyph";
import { symbolProps } from "@/components/ui/symbol-menu";
import { cx } from "@/lib/cx";
import { cableOf, labelAt, placeLabels, portsOf, type Rect } from "@/lib/cables";
import { countKinds, num } from "@/lib/format";
import { strandsOf, strongestOf, wordsOf, type Family } from "@/lib/relations";
import { arrangeMap, edgeId, rolesOf, strongest, viewOf, type Box as Place, type Mark } from "@/lib/map";
import type { MapData, MapNode } from "@/lib/types";

export const LINES = 60;
/** Few enough lines to write on each of them what it is. With more, the numbers alone, and then only the lines that are looked at. */
const WORDS = 10, NUMBERS = 16;
type Data = { n: MapNode; faded: boolean; chosen: boolean; picked: boolean; mark?: Mark; word: string; down: boolean; toggle: (n: MapNode) => void };

export const refOf = (n: MapNode) => (n.kind === "symbol" ? { id: n.symbol_id ?? undefined, name: n.label, path: n.path, start: n.line } : null);
export function metaOf(n: MapNode): string {
  if (n.kind === "outside") return n.key.startsWith("outside:") ? "outside service" : n.path;
  if (n.kind === "symbol") return `line ${n.line}`;
  if (n.kind === "file") return [n.layer !== "Other" && n.layer, n.lines && say("canvas.lines", num(n.lines))].filter(Boolean).join(", ");
  return say("canvas.files", n.kind === "package" ? "package, " : n.kind === "group" ? "group, " : "", num(n.files));
}

const Box = memo(function Box({ data }: NodeProps<Node<Data>>) {
  const { n, faded, chosen, picked, mark, word, down, toggle } = data, can = n.children > 0 && n.kind !== "outside", Icon = n.open ? Minus : Plus, layer = n.kind === "outside" ? (n.key.startsWith("outside:") ? "External" : "") : n.layer;
  const lines = n.kind === "file" || n.kind === "symbol" || !layer || layer === "Other" || n.kind === "outside" ? metaOf(n) : `${layer}, ${metaOf(n)}`;
  return (
    <div data-testid="map-node" data-key={n.key} data-kind={n.kind} data-open={n.open} data-layer={layer || undefined} data-chosen={picked || undefined} {...symbolProps(refOf(n))} title={n.reason || n.path || n.label} style={picked || (mark && !n.open) ? undefined : layerCard(layer, n.open ? 0 : chosen ? 12 : 5)}
      className={cx("group h-full w-full rounded-xl border transition-[opacity,border-color,box-shadow] duration-200", faded && "opacity-20", !n.open && n.kind !== "outside" && "shadow-key hover:shadow-sheet", (n.kind === "outside" || n.kind === "group") && "border-dashed", picked && "border-marker-text shadow-[0_0_0_4px_var(--marker-soft)]!", mark && !n.open ? "border-marker-text/60 bg-[linear-gradient(var(--marker-wash),var(--marker-wash)),linear-gradient(var(--raised),var(--raised))]" : picked && !n.open && "bg-raised", n.open && "bg-transparent!")}>
      <Handle type="target" position={down ? Position.Top : Position.Left} isConnectable={false} />
      {n.open && <span aria-hidden className="absolute inset-0 -z-1 rounded-xl opacity-60" style={{ background: layerCard(layer, 10).background }} />}
      <div className={cx("flex min-w-0 items-center px-2.5", n.open ? "h-10 gap-2" : "h-full gap-3")}>
        <LayerTile layer={layer} path={n.kind === "file" ? n.path || n.label : undefined} kind={n.kind} className={n.open ? "size-6 rounded-md [&_svg]:size-3.5" : undefined} />
        <span className={cx("min-w-0 flex-1", n.open && "flex items-baseline gap-2")}><span className={cx("block truncate font-semibold", n.kind === "file" || n.kind === "symbol" ? "font-mono text-xs" : "text-[0.8125rem]")}>{n.label}</span><span className={cx("block truncate text-2xs text-muted", n.open && "shrink-0")}>{lines}</span></span>
        {n.cycle && <RefreshCcw className="size-3 shrink-0 text-muted" aria-label={say("canvas.part-of-a-circle")} />}
        {mark && <span className="shrink-0 rounded-md bg-bg px-1.5 py-0.5 text-2xs font-medium" title={mark.upTo ? say("canvas.they-may-also-lie-in-the") : undefined}>{mark.upTo ? say("canvas.up-to") : ""}{n.kind === "file" ? word : `${mark.count} ${word}`}</span>}
        {can && <button type="button" tabIndex={-1} aria-label={`${n.open ? "Close" : "Open"} ${n.label}`} title={n.open ? say("canvas.close") : say("canvas.open-inside", num(n.children))} onClick={(e) => { e.stopPropagation(); toggle(n); }} onDoubleClick={(e) => e.stopPropagation()} className="-mr-0.5 flex size-6 shrink-0 items-center justify-center rounded-md border border-line bg-bg text-muted shadow-key transition-colors hover:border-line-strong hover:text-text"><Icon className="size-3.5" /></button>}
      </div>
      <Handle type="source" position={down ? Position.Bottom : Position.Right} isConnectable={false} />
    </div>
  );
});
const TYPES = { box: Box }, FIT = { padding: { top: "64px", right: "28px", bottom: "72px", left: "28px" }, maxZoom: 1.1, minZoom: 0.3 } as const;

export function Canvas({ d, chosen, link, way, marks, word, all, down, focus, family, held, show, onChoose, onLink, onToggle }: {
  d: MapData; chosen: string | null; /** The chosen line. */ link: string | null; /** Boxes on the way between two parts. */ way: ReadonlySet<string> | null; marks: Map<string, Mark> | null; word: string; all: boolean; down: boolean; /** The box to bring into view, such as one that was just opened. */ focus: string | null; /** Only links of this kind, and what they connect. */ family: Family | null; /** The kind that was chosen, not only pointed at: the view moves to its links. */ held: Family | null;
  /** Boxes that should all be in view, such as those a lesson speaks about. */ show?: ReadonlySet<string> | null; onChoose: (key: string | null) => void; onLink: (id: string) => void; onToggle: (n: MapNode) => void;
}) {
  const [over, setOver] = useState<string | null>(null), toggle = useRef(onToggle), open = useRef(onLink);
  useEffect(() => { toggle.current = onToggle; open.current = onLink; });
  const { places, ways } = useMemo(() => arrangeMap(d.nodes, strongest(d.edges, LINES * 2), down), [d, down]);
  const parents = useMemo(() => new Map(d.nodes.map((n) => [n.key, n.parent])), [d]);
  const roles = useMemo(() => (chosen ? rolesOf(d, chosen) : null), [d, chosen]);
  const drawn = useMemo(() => strongest(d.edges, all ? Infinity : LINES, roles || link ? new Set([...(roles ? [...roles.uses, ...roles.usedBy, ...roles.within] : []), ...(link ? [link] : [])]) : undefined), [d, all, roles, link]);
  const ends = useMemo(() => {
    if (!family) return null;
    const keys = new Set(drawn.filter((e) => strandsOf(e.kinds).some((s) => s.family === family)).flatMap((e) => [e.source, e.target]));
    for (const k of [...keys]) for (let p = parents.get(k); p; p = parents.get(p)) keys.add(p);
    return keys;
  }, [drawn, family, parents]);
  const wanted = useMemo(() => (held ? new Set(drawn.filter((e) => strandsOf(e.kinds).some((s) => s.family === held)).flatMap((e) => [e.source, e.target])) : null), [drawn, held]);
  const nodes: Node<Data>[] = useMemo(() => {
    const known = new Map(d.nodes.map((n) => [n.key, n])), depth = (n: MapNode): number => (known.has(n.parent) ? 1 + depth(known.get(n.parent)!) : 0);
    return [...d.nodes].sort((a, b) => depth(a) - depth(b)).map((n) => {
      const p = places.get(n.key)!, faded = ends ? !ends.has(n.key) : roles ? !roles.lit.has(n.key) : way ? !way.has(n.key) : marks ? !marks.has(n.key) : false;
      return { id: n.key, type: "box", position: { x: p.x, y: p.y }, width: p.width, height: p.height, ...(known.has(n.parent) ? { parentId: n.parent } : {}), zIndex: n.open ? depth(n) : 20, selected: n.key === chosen,
        ariaLabel: `${n.label}, ${n.kind}, ${metaOf(n)}${n.children ? (n.open ? ", open" : ", closed") : ""}`, data: { n, faded, chosen: !!roles?.chosen.has(n.key), picked: n.key === chosen, mark: marks?.get(n.key), word, down, toggle: (x) => toggle.current(x) } };
    });
  }, [d, places, roles, way, marks, word, chosen, down, ends]);
  const { ports, spots } = useMemo(() => {
    const rects = new Map<string, Rect>();
    for (const [key, p] of places) { let { x, y } = p; for (let k = parents.get(key); k && places.has(k); k = parents.get(k)) { x += places.get(k)!.x; y += places.get(k)!.y; } rects.set(key, { ...p, x, y }); }
    const links = drawn.map((e) => ({ source: e.source, target: e.target, via: ways.get(edgeId(e)) })), ports = portsOf(links, rects, down, 16), out = new Map<string, number>(), into = new Map<string, number>();
    for (const e of drawn) { out.set(e.source, (out.get(e.source) ?? 0) + 1); into.set(e.target, (into.get(e.target) ?? 0) + 1); }
    const labels = drawn.map((e, i) => ({ curve: cableOf(links[i]!, ports[i]!, rects, down), at: labelAt(out.get(e.source)!, into.get(e.target)!), width: strandsOf(e.kinds).slice(0, 3).reduce((n, s) => n + 20 + (drawn.length <= WORDS ? wordsOf(s.family, s.count).length : 3) * 5.6, 14) }));
    return { ports, spots: placeLabels(labels, d.nodes.filter((n) => !n.open).map((n) => rects.get(n.key)!)) };
  }, [d, drawn, places, ways, parents, down]);
  const edges: Edge<CableData>[] = useMemo(() => {
    const own = roles ? new Set([...roles.uses, ...roles.usedBy, ...roles.within]) : new Set<string>(), names = new Map(d.nodes.map((n) => [n.key, n.label]));
    if (link) own.add(link);
    return drawn.map((e, i) => {
      const id = edgeId(e), every = strandsOf(e.kinds), strands = family ? every.filter((s) => s.family === family) : every, on = !!way?.has(e.source) && way.has(e.target), lit = over === id || (family ? strands.length > 0 : own.has(id) || on);
      const shown = strands.length ? strands : every, calm = drawn.length > NUMBERS && !lit ? [strongestOf(shown)] : shown; // Many lines are easier to follow when each is one strand.
      const quiet = !lit && !!(family || roles || way || marks || link);
      return { id, source: e.source, target: e.target, type: "cable", focusable: false, zIndex: lit ? 30 : 10,
        data: { strands: calm, certainty: e.certainty, down, ...ports[i]!, via: ways.get(id), at: spots[i]!, lit, quiet, label: lit || drawn.length <= WORDS ? "words" : drawn.length <= NUMBERS ? "short" : "none", said: say("canvas.relies-on", names.get(e.source), names.get(e.target), countKinds(e.kinds), e.certainty), onOpen: (x) => open.current(x) } };
    });
  }, [d, drawn, roles, way, marks, link, over, down, family, ports, spots, ways]);
  return (
    <ReactFlow zIndexMode="manual" aria-label={say("canvas.map-of-the-repository")} nodes={nodes} edges={edges} nodeTypes={TYPES} edgeTypes={CABLES} fitViewOptions={FIT} minZoom={0.08} maxZoom={2} nodesDraggable={false} nodesConnectable={false} edgesFocusable={false} deleteKeyCode={null} selectionKeyCode={null} multiSelectionKeyCode={null} zoomOnDoubleClick={false} onlyRenderVisibleElements={nodes.length > 120}
      onNodeClick={(_, n) => onChoose(n.id)} onNodeDoubleClick={(_, n) => onToggle((n as Node<Data>).data.n)} onPaneClick={() => onChoose(null)} onEdgeClick={(_, e) => onLink(e.id)} onEdgeMouseEnter={(_, e) => setOver(e.id)} onEdgeMouseLeave={() => setOver(null)}
      onNodesChange={(all) => { for (const c of all) if (c.type === "select" && c.selected) onChoose(c.id); }}>
      <Fit places={places} parents={parents} focus={focus && places.has(focus) ? focus : null} wanted={wanted ?? show ?? null} least={!wanted && show ? 0.46 : READABLE} />
      <Background variant={BackgroundVariant.Dots} gap={24} size={1.25} color="var(--border)" />
      <Controls showInteractive={false} position="bottom-left" />
    </ReactFlow>
  );
}

/** Below this the names can no longer be read. What does not fit is reached by dragging, or seen whole with the button for it. */
const READABLE = 0.72;

function Fit({ places, parents, focus, wanted, least }: { /** How small it may become. In a lesson the parts have to be seen together, and their names stand beside the map. */ least: number; places: ReadonlyMap<string, Place>; parents: ReadonlyMap<string, string>; focus: string | null; wanted: ReadonlySet<string> | null }) {
  const { setViewport } = useReactFlow(), width = useViewportStore((s) => s.width), height = useViewportStore((s) => s.height), ready = width > 0 && height > 0, size = useRef([0, 0]), seen = !!wanted?.size;
  useEffect(() => { size.current = [width, height]; });
  useEffect(() => {
    if (!ready || seen) return; // the effect below shows them together
    const t = requestAnimationFrame(() => void setViewport(viewOf(places, parents, focus, size.current[0]!, size.current[1]!, READABLE, 76)));
    return () => cancelAnimationFrame(t);
  }, [ready, places, parents, focus, setViewport, seen]);
  useEffect(() => {
    if (!ready || !wanted?.size) return;
    const only = new Map([...wanted].filter((k) => places.has(k)).map((k): [string, Place] => { const p = places.get(k)!; let { x, y } = p; for (let u = parents.get(k); u && places.has(u); u = parents.get(u)) { x += places.get(u)!.x; y += places.get(u)!.y; } return [k, { ...p, x, y }]; }));
    void setViewport(viewOf(only, new Map(), null, size.current[0]!, size.current[1]!, least, 76), { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 350 });
  }, [ready, wanted, places, parents, setViewport, least]);
  return null;
}

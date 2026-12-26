"use client";
/** The same links as a table, after the matrix of CodeArchy (MIT), see THIRD_PARTY_NOTICES.md. It stays readable where a drawing becomes a knot. */
import { useMemo } from "react";
import { cx } from "@/lib/cx";
import { countKinds, num } from "@/lib/format";
import { hueVar } from "@/lib/hues";
import { cellSize, edgeId, heat, tableOrder } from "@/lib/map";
import { RELATIONS, strandsOf, strongestOf } from "@/lib/relations";
import type { MapData, MapNode } from "@/lib/types";

const HEAD = 116, SIDE = 208;
export function LinkTable({ d, chosen, link, onChoose, onLink, onToggle }: { d: MapData; chosen: string | null; link: string | null; onChoose: (key: string) => void; onLink: (id: string) => void; onToggle: (n: MapNode) => void }) {
  const { keys, circle } = useMemo(() => tableOrder(d.nodes, d.edges), [d]), byKey = useMemo(() => new Map(d.nodes.map((n) => [n.key, n])), [d]);
  const linked = new Set(d.edges.flatMap((e) => [e.source, e.target])), shown = keys.filter((k) => linked.has(k)), at = new Map(shown.map((k, i) => [k, i]));
  const cells = d.edges.filter((e) => at.has(e.source) && at.has(e.target) && e.source !== e.target), max = Math.max(1, ...cells.map((e) => e.weight)), back = cells.filter((e) => at.get(e.target)! > at.get(e.source)!).length, size = cellSize(shown.length, 760);
  if (!cells.length) return <p className="p-6 text-muted">No links between these parts. Open one to see what is inside it.</p>;
  const label = (k: string) => byKey.get(k)?.label ?? k;
  return (
    <div data-testid="map-table" className="absolute inset-0 overflow-auto p-4" tabIndex={0} role="group" aria-label="Links as a table">
      <p className="mb-3 max-w-prose text-[0.8125rem] text-muted">Each row relies on the columns that are filled, in the colour of the kind of link that says most. What others rest on comes first. {back ? <><span className="font-medium text-text">{num(back)} {back === 1 ? "link lies" : "links lie"} above the diagonal</span>: those parts rely on each other in a circle, and are framed.</> : "Nothing lies above the diagonal, so there are no circles here."}</p>
      <div className="relative" style={{ width: SIDE + shown.length * size, height: HEAD + shown.length * size }}>
        {shown.map((k, i) => <button key={`c${k}`} type="button" tabIndex={-1} title={byKey.get(k)?.path || label(k)} onClick={() => onChoose(k)} className={cx("absolute top-0 flex items-end justify-center overflow-hidden text-xs hover:text-text", chosen === k ? "font-medium text-text" : "text-muted")} style={{ left: SIDE + i * size, width: size, height: HEAD - 6 }}><span className="max-h-full truncate [writing-mode:vertical-rl] rotate-180">{label(k)}</span></button>)}
        {shown.map((k, i) => <button key={k} type="button" data-key={k} title={byKey.get(k)?.path || label(k)} onClick={() => onChoose(k)} onDoubleClick={() => onToggle(byKey.get(k)!)} className={cx("absolute left-0 truncate rounded-sm pr-2 text-right text-xs", chosen === k ? "bg-marker-wash font-medium" : circle.has(k) ? "text-text hover:bg-hover" : "text-muted hover:bg-hover hover:text-text")} style={{ top: HEAD + i * size, width: SIDE - 6, height: size }}>{circle.has(k) && <span className="text-faint">circle · </span>}{label(k)}</button>)}
        <div className="absolute border border-line" style={{ left: SIDE, top: HEAD, width: shown.length * size + 2, height: shown.length * size + 2, backgroundImage: "linear-gradient(var(--border) 1px, transparent 1px), linear-gradient(90deg, var(--border) 1px, transparent 1px)", backgroundSize: `${size}px ${size}px` }}>
          {shown.map((k, i) => <div key={k} aria-hidden className="absolute bg-hover" style={{ left: i * size, top: i * size, width: size, height: size }} />)}
          {cells.map((e) => {
            const id = edgeId(e), r = at.get(e.source)!, c = at.get(e.target)!, step = heat(e.weight, max), hue = hueVar(RELATIONS[strongestOf(strandsOf(e.kinds)).family].hue), said = `${label(e.source)} relies on ${label(e.target)}, ${countKinds(e.kinds)}, ${e.certainty}${c > r ? ", part of a circle" : ""}`;
            return <button key={id} type="button" data-testid="map-cell" title={said} aria-label={said} onClick={() => onLink(id)} className={cx("absolute flex items-center justify-center rounded-[3px] text-2xs font-medium text-text tabular-nums outline-offset-[-2px] transition-shadow hover:shadow-[inset_0_0_0_1.5px_var(--text)]", c > r && "ring-1 ring-marker-text ring-inset", link === id && "ring-2 ring-text ring-inset", e.certainty === "inferred" && "border border-dashed")} style={{ left: c * size + 1, top: r * size + 1, width: size - 1, height: size - 1, borderColor: hue, background: `color-mix(in srgb, ${hue} ${[10, 17, 25, 34, 44][step - 1]}%, var(--bg))` }}>{size >= 28 && (e.weight > 999 ? `${Math.round(e.weight / 1000)}k` : e.weight)}</button>;
          })}
        </div>
      </div>
    </div>
  );
}

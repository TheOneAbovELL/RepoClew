"use client";
import { AppWindow, ArrowRightLeft, Database, FileInput, FlaskConical, Play, Settings2, Shapes, type LucideIcon } from "lucide-react";
import { EdgeLabelRenderer, type Edge, type EdgeProps } from "@xyflow/react";
import { memo, useId, type MouseEvent } from "react";
import { Help, Tip } from "@/components/ui/basic";
import { curve, strandWidth, type Stop } from "@/lib/cables";
import { cx } from "@/lib/cx";
import { hueVar } from "@/lib/hues";
import { RELATIONS, wordsOf, type Family, type Head } from "@/lib/relations";
import type { Certainty } from "@/lib/types";

export const FAMILY_ICON: Record<Family, LucideIcon> = { requests: ArrowRightLeft, calls: Play, data: Database, shows: AppWindow, types: Shapes, imports: FileInput, setup: Settings2, tests: FlaskConical };
export const colourOf = (f: Family) => hueVar(RELATIONS[f].hue);

/** The end of a strand, pointing right, with its tip at 0. */
function HeadShape({ head, colour }: { head: Head; colour: string }) {
  const line = { fill: "none", stroke: colour, strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round" } as const;
  if (head === "double") return <path d="M-11,-4.5 L-6,0 L-11,4.5 M-5.5,-4.5 L-0.5,0 L-5.5,4.5" {...line} />;
  if (head === "open") return <path d="M-6,-4.5 L-0.5,0 L-6,4.5" {...line} />;
  if (head === "hollow") return <path d="M-9,-5 L-0.5,0 L-9,5 Z" {...line} fill="var(--bg)" strokeWidth={1.4} />;
  if (head === "diamond") return <path d="M-10,0 L-5,-4 L0,0 L-5,4 Z" fill={colour} />;
  if (head === "ring") return <circle cx={-4.5} r={3.6} {...line} fill="var(--bg)" />;
  return <><path d={head === "barred" ? "M-10.5,-4.5 L-3,0 L-10.5,4.5 Z" : "M-8.5,-4.5 L0,0 L-8.5,4.5 Z"} fill={colour} stroke={colour} strokeWidth={1} strokeLinejoin="round" />{head === "barred" && <path d="M-1,-5 V5" {...line} strokeWidth={2} />}</>;
}
/** How much of the line the head replaces. */
const BACK: Record<Head, number> = { filled: 7, double: 6, barred: 9, hollow: 9, open: 1, diamond: 9, ring: 8 };

/** The same line as in the drawing, for the key and for lists. */
export function RelationMark({ family, certainty = "verified", className }: { family: Family; certainty?: Certainty; className?: string }) {
  const colour = colourOf(family), { head } = RELATIONS[family];
  return <svg width="34" height="12" viewBox="0 -6 34 12" aria-hidden className={cx("shrink-0", className)}><circle cx="2.5" r="2" fill={colour} /><path d={`M4,0 H${33 - BACK[head]}`} stroke={colour} strokeWidth="1.8" strokeDasharray={certainty === "inferred" ? "4 3" : undefined} /><g transform="translate(33 0)"><HeadShape head={head} colour={colour} /></g></svg>;
}
export function FamilyIcon({ family, className }: { family: Family; className?: string }) {
  const Icon = FAMILY_ICON[family];
  return <Icon aria-hidden className={className} style={{ color: colourOf(family) }} />;
}

export type CableData = {
  strands: { family: Family; count: number }[]; certainty: Certainty; down: boolean; from: number; to: number; /** The ways it takes around other boxes. */ via?: readonly Stop[]; /** Where on the line its label lies. */ at: number;
  /** Looked at: it is drawn over the boxes, and something runs along it. */ lit: boolean; quiet: boolean; label: "words" | "short" | "none"; /** Own words for the label, such as the field that links two tables. */ text?: string; said: string; cycle?: boolean; onOpen?: (id: string) => void;
};
const GAP = 9;

/** A relationship. One strand for each kind, in its colour and with its own head. It grows stronger towards the side that is relied on, which reads faster than a head alone. */
export const Cable = memo(function Cable({ id, sourceX, sourceY, targetX, targetY, data }: EdgeProps<Edge<CableData>>) {
  const key = useId(), d = data!, Label = d.onOpen ? "button" : "span", { down } = d, shown = d.strands.slice(0, 3), n = shown.length;
  const lines = shown.map((s, i) => {
    const off = (i - (n - 1) / 2) * GAP, { head } = RELATIONS[s.family], back = BACK[head];
    const [sx, sy, tx, ty] = down ? [sourceX + d.from + off, sourceY, targetX + d.to + off, targetY - 2] : [sourceX, sourceY + d.from + off, targetX - 2, targetY + d.to + off];
    return { ...s, head, sx, sy, tx, ty, colour: colourOf(s.family), curve: curve({ x: sx, y: sy }, { x: down ? tx : tx - back, y: down ? ty - back : ty }, down, d.via?.map((p) => (down ? { ...p, x: p.x + off } : { ...p, y: p.y + off }))) };
  });
  const middle = lines[Math.floor((n - 1) / 2)]!, a = lines[0]!.curve.at(d.at), z = lines.at(-1)!.curve.at(d.at), place = { x: (a.x + z.x) / 2, y: (a.y + z.y) / 2 };
  return (
    <g className="transition-opacity duration-200" style={{ opacity: d.quiet ? 0.1 : 1 }}>
      <path d={middle.curve.path} fill="none" stroke="transparent" strokeWidth={14 + (n - 1) * GAP} className="react-flow__edge-interaction" />
      {lines.map((l, i) => {
        const width = strandWidth(l.count) + (d.lit ? 0.6 : 0), grow = `${key}-${i}`;
        return (
          <g key={l.family}>
            <linearGradient id={grow} gradientUnits="userSpaceOnUse" x1={l.sx} y1={l.sy} x2={down ? l.sx : l.tx} y2={down ? l.ty : l.sy}><stop offset="0" stopColor={l.colour} stopOpacity={d.lit ? 0.6 : 0.38} /><stop offset="0.75" stopColor={l.colour} stopOpacity="1" /></linearGradient>
            {/* A thin rim in the colour of the ground keeps crossing lines apart. */}
            <path d={l.curve.path} fill="none" stroke="var(--bg)" strokeWidth={width + 3.5} />
            <path d={l.curve.path} fill="none" stroke={`url(#${grow})`} strokeWidth={width} strokeDasharray={d.certainty === "inferred" ? "6 4.5" : undefined} />
            {d.lit && <path d={l.curve.path} fill="none" stroke="var(--bg)" strokeWidth={Math.max(1.4, width - 1)} strokeLinecap="round" strokeDasharray="0.1 21.9" className="motion-safe:animate-[along_900ms_linear_infinite] motion-reduce:hidden" />}
            <circle cx={l.sx} cy={l.sy} r={2.6} fill={l.colour} stroke="var(--bg)" strokeWidth={1.2} />
            <g transform={`translate(${l.tx} ${l.ty}) rotate(${down ? 90 : 0})`}><HeadShape head={l.head} colour={l.colour} /></g>
          </g>
        );
      })}
      {d.label !== "none" && !d.quiet && (
        <EdgeLabelRenderer>
          <Label data-testid="cable-label" title={d.said} {...(d.onOpen ? { type: "button" as const, onClick: (e: MouseEvent) => { e.stopPropagation(); d.onOpen!(id); } } : {})}
            className={cx("nodrag nopan absolute flex items-center gap-1.5 rounded-full border bg-bg px-2 py-0.5 text-2xs whitespace-nowrap text-text shadow-key transition-[border-color,box-shadow] duration-150", d.onOpen && "pointer-events-auto hover:shadow-pop", d.lit ? "border-line-strong" : "border-line")} style={{ transform: `translate(-50%, -50%) translate(${place.x}px, ${place.y}px)`, zIndex: d.lit ? 40 : 12 }}>
            {d.text ? <><FamilyIcon family={middle.family} className="size-3" /><span className="font-mono">{d.text}</span></> : lines.map((l) => <span key={l.family} className="flex items-center gap-1"><FamilyIcon family={l.family} className="size-3" />{d.label === "words" ? wordsOf(l.family, l.count) : l.count}</span>)}
            {d.strands.length > n && <span className="text-faint">+{d.strands.length - n}</span>}<span className="sr-only">. {d.said}</span>
          </Label>
        </EdgeLabelRenderer>
      )}
    </g>
  );
});
export const CABLES = { cable: Cable };

/** The key, which is also the filter: pointing at a kind shows it alone, pressing it keeps it so. */
export function RelationKey({ list, only, onOnly, onOver, inferred, className }: { list: { family: Family; count: number }[]; only: Family | null; onOnly: (f: Family | null) => void; onOver: (f: Family | null) => void; inferred: boolean; className?: string }) {
  if (!list.length) return null;
  return (
    <div data-testid="relation-key" role="group" aria-label="Kinds of links. Choose one to see it alone." className={cx("pointer-events-none absolute right-3 bottom-3 left-14 z-10 flex justify-center max-sm:bottom-7 max-sm:left-12", className)}>
      <div className="pointer-events-auto flex max-w-full items-center gap-0.5 overflow-x-auto rounded-xl border border-line bg-bg p-1 shadow-sheet [scrollbar-width:none]" onMouseLeave={() => onOver(null)}>
        {list.map(({ family: f, count }) => (
          <Tip key={f} side="top" label={RELATIONS[f].about}>
            <button type="button" data-testid="relation-kind" data-kind={f} aria-pressed={only === f} onMouseEnter={() => onOver(f)} onFocus={() => onOver(f)} onBlur={() => onOver(null)} onClick={() => onOnly(only === f ? null : f)}
              className={cx("flex shrink-0 items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs transition-colors duration-150 max-sm:gap-1.5 max-sm:px-1.5", only === f ? "bg-hover font-medium shadow-[inset_0_0_0_1px_var(--border-strong)]" : "text-muted hover:bg-hover hover:text-text", only && only !== f && "opacity-55")}>
              <RelationMark family={f} />{RELATIONS[f].label}{" "}<span className="text-faint tabular-nums">{count}</span><span className="sr-only"> {count === 1 ? "link" : "links"}</span>
            </button>
          </Tip>
        ))}
        <span className="ml-1 flex shrink-0 items-center gap-3 border-l border-line py-1 pr-2 pl-3 text-2xs text-muted max-lg:hidden">
          <span className="flex items-center gap-1.5"><Sample />verified</span>{inferred && <span className="flex items-center gap-1.5"><Sample dashed />inferred</span>}
          <Help>A solid line is proven in the source. A broken one is a likely match, such as a request address that fits a route. A line for several links is solid when at least one of them is proven.</Help>
        </span>
      </div>
    </div>
  );
}
const Sample = ({ dashed }: { dashed?: boolean }) => <svg width="20" height="4" aria-hidden><line x2="20" y1="2" y2="2" stroke="currentColor" strokeWidth="1.75" strokeDasharray={dashed ? "5 3.5" : undefined} /></svg>;

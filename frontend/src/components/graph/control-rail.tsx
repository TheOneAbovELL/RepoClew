"use client";
import { say } from "@/lib/say";
import { useMemo, useState } from "react";
import { cx } from "@/lib/cx";
import { railOf } from "@/lib/rail";
import type { ControlFlow } from "@/lib/types";

const ROW = 42, GAP = 11;
const KIND: Record<ControlFlow["nodes"][number]["kind"], string> = { entry: "Start", exit: "End", step: "", branch: "Decision", loop: "Loop", return: "Return", raise: "Error", handler: say("control-rail.handles-an-error") };

/** What a step can lead to, in words, so that the drawing is never the only way to know. */
function exits(d: ControlFlow, r: ReturnType<typeof railOf>, id: string): string {
  const n = r.nodes.find((x) => x.id === id)!, place = (t: string) => { const x = r.nodes.find((y) => y.id === t); return !x ? "" : x.kind === "exit" ? "end" : `line ${x.start}`; };
  const out = r.edges.filter((e) => e.source === id);
  if (n.kind === "branch") { const yes = out.filter((e) => e.kind === "true"), no = out.find((e) => e.kind === "false"); return [yes.length === 1 ? `yes: ${place(yes[0]!.target)}` : yes.length ? say("control-rail.cases", yes.length) : "", no && `${yes.length > 1 ? "otherwise" : "no"}: ${place(no.target)}`].filter(Boolean).join(", "); }
  if (n.kind === "loop") { const done = out.find((e) => e.kind === "done" || e.kind === "false"); return done ? `then: ${place(done.target)}` : ""; }
  const back = out.find((e) => e.kind === "repeat");
  return back ? `back to ${place(back.target)}` : "";
}

export function ControlRail({ flow, onPoint, onOpen }: { flow: ControlFlow; onPoint: (r: { start: number; end: number } | null) => void; onOpen: (start: number, end: number) => void }) {
  const r = useMemo(() => railOf(flow), [flow]), [at, setAt] = useState(-1);
  const lanes = Math.min(r.lanes, 9), spine = lanes * GAP + 12, y = (i: number) => i * ROW + ROW / 2;
  const enter = (i: number) => { setAt(i); const n = r.nodes[i]!; onPoint(n.start ? { start: n.start, end: n.end } : null); };
  const leave = () => { setAt(-1); onPoint(null); };
  return (
    <div className="relative">
      <svg aria-hidden width={spine + 8} height={r.nodes.length * ROW} className="absolute top-0 left-0">
        {r.adjacent.map((on, i) => on && <line key={i} x1={spine} x2={spine} y1={y(i)} y2={y(i + 1)} stroke={at === i ? "var(--marker-text)" : "var(--border-strong)"} strokeWidth="1.25" />)}
        {[...r.jumps].sort((a, b) => Number(a.from === at) - Number(b.from === at)).map((j, i) => {
          const x = spine - 10 - Math.min(j.lane, 8) * GAP, down = j.to > j.from ? 1 : -1, a = y(j.from) + 4 * down, b = y(j.to) - 4 * down, color = j.from === at ? "var(--marker-text)" : "var(--border-strong)";
          return <g key={i} stroke={color} fill="none" strokeWidth="1.25"><path d={`M${spine - 4} ${a} H${x + 4} Q${x} ${a} ${x} ${a + 4 * down} V${b - 4 * down} Q${x} ${b} ${x + 4} ${b} H${spine - 5}`} /><path d={`M${spine - 8} ${b - 3} L${spine - 4.5} ${b} L${spine - 8} ${b + 3}`} /></g>;
        })}
        {r.nodes.map((n, i) => {
          const split = n.kind === "branch" || n.kind === "loop", stop = n.kind === "exit" || n.kind === "return" || n.kind === "raise";
          return split ? <rect key={n.id} x={spine - 4} y={y(i) - 4} width="8" height="8" transform={`rotate(45 ${spine} ${y(i)})`} fill="var(--panel)" stroke="var(--text)" strokeWidth="1.5" /> : <circle key={n.id} cx={spine} cy={y(i)} r="3.5" fill={stop ? "var(--panel)" : "var(--text)"} stroke="var(--text)" strokeWidth="1.5" />;
        })}
      </svg>
      <ol style={{ paddingLeft: spine + 8 }}>
        {r.nodes.map((n, i) => {
          const leads = exits(flow, r, n.id), kind = KIND[n.kind];
          return (
            <li key={n.id} style={{ height: ROW }}>
              <button type="button" data-testid="control-node" data-kind={n.kind} data-start={n.start} disabled={n.kind === "exit"} onMouseEnter={() => enter(i)} onMouseLeave={leave} onFocus={() => enter(i)} onBlur={leave} onClick={() => onOpen(n.start, n.end)} className="flex h-full w-full min-w-0 flex-col justify-center rounded-md px-1.5 text-left enabled:hover:bg-hover">
                <span className="flex w-full justify-between gap-2 text-2xs text-muted"><span>{n.kind === "exit" ? kind : kind ? say("control-rail.line", kind, n.start) : say("control-rail.line-2", n.start)}</span>{leads && <span className="truncate text-text">{leads}</span>}</span>
                {n.kind !== "exit" && <code className={cx("block w-full truncate text-xs", (n.kind === "branch" || n.kind === "loop") && "font-semibold")} title={n.label}>{n.label}</code>}
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

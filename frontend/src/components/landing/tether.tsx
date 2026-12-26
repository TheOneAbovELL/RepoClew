"use client";
import { useEffect, useState, type RefObject } from "react";

type Drawn = { d: string; from: [number, number]; to: [number, number] };

/**
 * A thread from one part of a page to another: from a line of code to what is said about it.
 * It is measured, so it follows scrolling and resizing. Inside a box that scrolls, mark the box with `data-port`: the thread stops at its edge.
 * `across` crosses the gap between two boxes, `around` hangs from the left of one and comes back to the left of the other.
 */
export function Tether({ box, from, to, shape, redraw }: { box: RefObject<HTMLElement | null>; from: string; to: string; shape: "across" | "around"; redraw: string }) {
  const [line, setLine] = useState<Drawn | null>(null);
  useEffect(() => {
    const root = box.current;
    if (!root) return;
    const measure = () => {
      const a = root.querySelector(from), b = root.querySelector(to);
      if (!a || !b || !a.getClientRects().length || !b.getClientRects().length) return setLine(null);
      const r = root.getBoundingClientRect(), port = (el: Element) => (el.closest("[data-port]") ?? el).getBoundingClientRect();
      // Tied to the first line of what it reaches, and never outside the box that line scrolls in.
      const middle = (el: Element) => { const e = el.getBoundingClientRect(), p = port(el); return Math.round(Math.min(Math.max(e.top + Math.min(e.height / 2, 14), p.top + 8), p.bottom - 8) - r.top); };
      const y1 = middle(a), y2 = middle(b);
      if (shape === "across") {
        const x1 = Math.round(port(a).right - r.left), x2 = Math.round(port(b).left - r.left), bend = (x2 - x1) * 0.6;
        // Stacked above one another, there is no gap to cross.
        return setLine(x2 - x1 < 12 ? null : { d: `M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`, from: [x1, y1], to: [x2, y2] });
      }
      const x1 = Math.round(a.getBoundingClientRect().left - r.left), x2 = Math.round(b.getBoundingClientRect().left - r.left) - 12, out = Math.min(x1, x2) - 34;
      setLine({ d: `M${x1} ${y1}C${out} ${y1} ${out} ${y2} ${x2} ${y2}`, from: [x1, y1], to: [x2, y2] });
    };
    let frame = 0;
    const later = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(measure); };
    const size = new ResizeObserver(later);
    size.observe(root);
    root.addEventListener("scroll", later, true);
    void document.fonts?.ready.then(later);
    later();
    return () => { cancelAnimationFrame(frame); size.disconnect(); root.removeEventListener("scroll", later, true); };
  }, [box, from, to, shape, redraw]);

  if (!line) return null;
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-0 z-10 size-full overflow-visible text-thread">
      <path key={redraw} className="animate-draw" d={line.d} pathLength={1} strokeDasharray={1} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <circle cx={line.from[0]} cy={line.from[1]} r="3" fill="currentColor" />
      <circle key={`knot ${redraw}`} className="animate-knot" cx={line.to[0]} cy={line.to[1]} r="4" fill="currentColor" />
    </svg>
  );
}

/** One stop on the way through the code. */
export interface Stop { /** Its number in the browser's history entry. */ id: number; path: string; start: number; end: number; whole: boolean; name?: string; /** Reached by a jump inside the workspace, so the browser holds it right after the stop before it. */ linked?: boolean }
export interface Trail { stops: Stop[]; at: number }

const MOST = 60;
export const sameStop = (a: Stop | undefined, b: Omit<Stop, "id">): boolean => !!a && a.path === b.path && a.whole === b.whole && (a.whole || (a.start === b.start && a.end === b.end));

/** Adds a stop after the current one. What lay ahead is dropped, as in a browser. */
export function pushStop(t: Trail, stop: Omit<Stop, "id">): Trail {
  const before = t.stops.slice(0, t.at + 1), stops = [...before, { ...stop, id: (before.at(-1)?.id ?? 0) + 1 }], cut = Math.max(0, stops.length - MOST);
  return { stops: stops.slice(cut), at: stops.length - 1 - cut };
}
/** How far the browser has to go to reach a stop, or null when another page lies between. */
export function distance(t: Trail, to: number): number | null {
  const [lo, hi] = [Math.min(t.at, to), Math.max(t.at, to)];
  return t.stops.slice(lo + 1, hi + 1).every((s) => s.linked) ? to - t.at : null;
}
/** Reads what this browser tab remembers. Anything unexpected starts afresh. */
export function readTrail(raw: string | null): Trail {
  try {
    const t = JSON.parse(raw ?? "") as Partial<Trail>;
    if (Array.isArray(t.stops) && typeof t.at === "number" && t.stops.length && t.stops.every((s) => typeof s?.path === "string" && typeof s.start === "number" && typeof s.id === "number")) return { stops: t.stops, at: Math.min(Math.max(0, t.at), t.stops.length - 1) };
  } catch { /* Nothing was kept. */ }
  return { stops: [], at: -1 };
}

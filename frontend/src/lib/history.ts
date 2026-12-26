import { say } from "@/lib/say";
import type { History } from "./types";

/** Run by the person, in the folder of the project. The server never runs Git. */
export const HISTORY_COMMAND = "git -c core.fsmonitor=false log --no-ext-diff --no-textconv --no-merges -M --numstat --date=unix --format=%x01%H%x1f%at%x1f%aN%x1f%aE -n 20000 --output=history.txt";

/** Five steps, so that neighbours can be told apart and named. */
export const STEPS = [say("history.no-recorded-change"), "Quiet", say("history.some-change"), "Busy", "Busiest"] as const;
export const stepOf = (heat: number): number => (heat <= 0 ? 0 : Math.min(4, 1 + Math.floor(Math.min(0.999, heat) * 4)));

/** The people with the most changes, in a steady order. Everyone else is one group. */
export function mainPeople(h: Pick<History, "files">, limit = 5): string[] {
  const total = new Map<string, number>();
  for (const f of h.files) for (const p of f.people) total.set(p.name, (total.get(p.name) ?? 0) + p.share * f.changed);
  return [...total].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, limit).map(([name]) => name);
}
export const percent = (share: number): string => `${Math.round(share * 100)}%`;
export const day = (iso: string): string => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "");

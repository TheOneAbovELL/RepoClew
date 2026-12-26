import { say, word } from "@/lib/say";
import type { Repo } from "./types";

/** Language of dates and numbers. */
const PLACE = (process.env.NEXT_PUBLIC_LANGUAGE ?? "en").replace(/^(en|xx)$/, "en-GB");
const number = new Intl.NumberFormat(PLACE);
export const num = (n: number | undefined): string => number.format(n ?? 0);
export const plural = (n: number, one: string, many = `${one}s`): string => `${num(n)} ${word(n === 1 ? one : many)}`;

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  return n < 1 << 20 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB` : `${(n / (1 << 20)).toFixed(1)} MB`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return word("never");
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 60) return word("just now");
  if (s < 3600) return say("format.min-ago", Math.floor(s / 60));
  if (s < 86400) return say("format.h-ago", Math.floor(s / 3600));
  if (s < 86400 * 7) return say("format.ago", plural(Math.floor(s / 86400), "day"));
  return new Date(iso).toLocaleDateString(PLACE, { day: "numeric", month: "short", year: "numeric" });
}

export const dateTime = (iso: string): string => new Date(iso).toLocaleString(PLACE, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
export const versionName = (v: { number: number; commit_sha: string }): string => `${say("format.version", v.number)}${v.commit_sha ? ` (${v.commit_sha.slice(0, 7)})` : ""}`;
export const sourceName = (r: Pick<Repo, "source" | "source_ref" | "branch">): string =>
  r.source === "github" ? `${r.source_ref}${r.branch ? `, branch ${r.branch}` : ""}` : { zip: say("format.zip-upload"), local: say("format.local-folder"), sample: say("format.bundled-sample") }[r.source];

export function browserName(agent: string): string {
  const b = /Edg\//.test(agent) ? "Edge" : /OPR\//.test(agent) ? "Opera" : /Firefox\//.test(agent) ? "Firefox" : /Chrome\//.test(agent) ? "Chrome" : /Safari\//.test(agent) ? "Safari" : "";
  const os = /Android/.test(agent) ? "Android" : /iPhone|iPad/.test(agent) ? "iOS" : /Windows/.test(agent) ? "Windows" : /Mac OS/.test(agent) ? "macOS" : /Linux/.test(agent) ? "Linux" : "";
  return b && os ? `${b} on ${os}` : b || os || agent.slice(0, 40) || say("format.unknown-device");
}

export const KINDS: Record<string, string> = { calls: word("calls"), renders: word("renders"), requests: say("format.sends-a-request-to"), queries: say("format.reads-or-writes"), imports: word("imports"), inherits: word("extends"), relates: say("format.is-linked-to"), references: word("mentions"), implements: word("implements"), overrides: word("replaces"), publishes: say("format.hands-work-to"), handles: word("handles"), guards: word("runs before"), configures: word("sets up"), tests: word("tests"), creates: word("creates") };

const COUNTED: Record<string, [string, string]> = { imports: ["import", "imports"], calls: ["call", "calls"], references: ["mention", "mentions"], inherits: ["extension", "extensions"], implements: ["implementation", "implementations"], overrides: ["override", "overrides"], requests: ["request", "requests"], queries: [say("format.use-of-data"), say("format.uses-of-data")], relates: ["data link", "data links"], renders: ["part shown", "parts shown"], publishes: ["hand-over", "hand-overs"], handles: ["handler", "handlers"], guards: ["guard", "guards"], configures: ["setting", "settings"], tests: ["test", "tests"] };
/** “3 calls, 1 import”, most first. */
export const countKinds = (kinds: Record<string, number>): string => Object.entries(kinds).sort((a, b) => b[1] - a[1]).map(([k, n]) => plural(n, ...(COUNTED[k] ?? [k, k]))).join(", ");

/** Only same-site paths inside the app may be used after signing in. */
export function safeNext(next: string | null, origin: string): string {
  try {
    // The browser's own parser decides, because "/app/../..//host" and "/\\host" only show where they lead once resolved.
    const to = new URL(next ?? "", origin);
    if (to.origin === origin && (to.pathname === "/app" || to.pathname.startsWith("/app/"))) return to.pathname + to.search + to.hash;
  } catch {
    // Not an address.
  }
  return "/app/";
}

/** The server has no separate status for this, only a fixed reason. */
export const wasCancelled = (job: { status: string; error: string } | null | undefined): boolean => job?.status === "failed" && /^the import was cancelled/i.test(job.error);
/** Files whose analysis was stopped. They can be read, but nothing can be explained in them. */
export const notAnalysed = (note: string | undefined): boolean => !!note?.startsWith("Not analysed");

/** The one way to write a place in the code: the file with its folder, and the line. The full path belongs in the title. */
export function where(path: string, line?: number, end?: number): string {
  const short = path.split("/").slice(-2).join("/");
  return line ? `${short}:${line}${end && end > line ? `–${end}` : ""}` : short;
}

/** File names for a short list. A name that stands for several files gets as many parent folders as it takes to tell them apart. */
export function shortNames(paths: string[], least = 1): Map<string, string> {
  const all = [...new Set(paths)].map((p) => p.split("/")), tail = (p: string[], n: number) => p.slice(-n).join("/");
  return new Map(all.map((p) => {
    let n = least;
    while (n < p.length && all.some((o) => o !== p && tail(o, n) === tail(p, n))) n++;
    return [p.join("/"), tail(p, n)];
  }));
}

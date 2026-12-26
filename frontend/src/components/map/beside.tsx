"use client";
import { rich, say } from "@/lib/say";
import { ArrowLeftRight, X } from "lucide-react";
import type { ReactNode } from "react";
import { Button, ErrorState, IconButton, SkeletonText } from "@/components/ui/basic";
import { num, plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Between, PartFacts, SideBySide } from "@/lib/types";
import { openCode } from "@/lib/workspace";

const HEAT = (h: number) => (h > 0.66 ? "busy lately" : h > 0.25 ? say("beside.some-recent-change") : "quiet");

/** Two parts of the map in two columns, row by row, and below them what lies between. */
export function Beside({ repo, a, b, close, swap }: { repo: string; a: string; b: string; close: () => void; swap: () => void }) {
  const q = useRepoData<SideBySide>(repo, "side-by-side", { a, b }), d = q.data;
  const list = (x: string[], more = 0) => (x.length ? <ul>{x.map((y) => <li key={y} className="truncate" title={y}>{y}</li>)}{more > 0 && <li className="text-faint">{rich("beside.more", num(more))}</li>}</ul> : <span className="text-faint">{say("beside.none-found")}</span>);
  const rows: [string, (p: PartFacts) => ReactNode][] = [
    [say("beside.what-it-is"), (p) => p.about ? <>{p.about}{p.main_file && p.kind !== "file" && <button type="button" className="mt-1 block truncate font-mono text-2xs text-faint underline underline-offset-3" onClick={() => openCode(p.main_file, 1)}>{p.main_file.split("/").at(-1)}</button>}</> : <span className="text-faint">{say("beside.nothing-describes-it")}</span>],
    ["Size", (p) => <>{plural(p.files, "file")}, {plural(p.lines, "line")}<br />{plural(p.functions, "function")}, {plural(p.types, "type")}</>],
    ["Language", (p) => p.languages.map((l) => l.name).join(", ") || "none"],
    ["Layer", (p) => p.layer || "not clear"],
    [say("beside.built-with"), (p) => list(p.technologies.slice(0, 8), p.technologies.length - 8)],
    ["Answers", (p) => list(p.endpoints, p.endpoint_count - p.endpoints.length)],
    [say("beside.stored-data"), (p) => list(p.data.map((x) => `${x.name}: ${x.access.join(", ")}`))],
    [say("beside.relies-on"), (p) => plural(p.relies_on, "file")], [say("beside.used-by"), (p) => plural(p.used_by, "file")],
    ["Tests", (p) => p.tested.files ? say("beside.of-tested-directly-on-the-way", num(p.tested.direct), plural(p.tested.files, "file"), num(p.tested.indirect)) : say("beside.it-is-a-test-itself")],
    ["Changes", (p) => p.history ? <>{plural(p.history.commits, "commit")}, {HEAT(p.history.heat)}<br /><span className="text-faint">{p.history.people.join(", ")}</span></> : <span className="text-faint">{say("beside.no-history")}</span>],
  ];
  const between = (title: string, x: Between) => <section className="mt-5 border-t border-line pt-4"><h3 className="text-[0.8125rem] font-semibold">{title}</h3>{x.total ? <><p className="text-[0.8125rem] text-muted">{Object.entries(x.kinds).map(([k, n]) => `${k} ${num(n)}`).join(", ")}. {x.verified === x.total ? say("beside.all-proven") : say("beside.of-proven", num(x.verified), num(x.total))}</p><ul className="mt-2 grid gap-1.5">{x.evidence.map((e, i) => <li key={i}><button type="button" onClick={() => openCode(e.path, e.line)} className="block w-full rounded-md border border-line bg-bg px-2.5 py-1.5 text-left hover:border-line-strong"><code className="block truncate text-xs">{e.text.trim()}</code><span className="block truncate text-2xs text-faint">{where(e.path, e.line)}</span></button></li>)}</ul></> : <p className="text-[0.8125rem] text-muted">{say("beside.nothing-was-found-in-this-direction")}</p>}</section>;
  return (
    <aside data-testid="map-beside" aria-label={say("beside.two-parts-compared")} className="shrink-0 overflow-y-auto border-line bg-panel p-5 max-lg:h-[56%] max-lg:border-t lg:w-[34rem] lg:border-l">
      <div className="flex items-start justify-between gap-3"><h2 className="text-base font-semibold">{say("beside.side-by-side")}</h2><span className="flex gap-1"><Button size="sm" variant="ghost" onClick={swap}><ArrowLeftRight className="size-3.5" />{say("beside.swap")}</Button><IconButton label={say("beside.close")} onClick={close}><X className="size-4" /></IconButton></span></div>
      {q.isError ? <ErrorState className="mt-4" error={q.error} onRetry={() => void q.refetch()} /> : !d ? <SkeletonText lines={10} /> : <>
        <table className="mt-3 w-full table-fixed text-[0.8125rem]"><thead><tr><th scope="col" className="w-20"><span className="sr-only">{say("beside.subject")}</span></th>{[d.a, d.b].map((p) => <th key={p.key} scope="col" title={p.key} className="truncate pr-3 pb-2 text-left font-semibold">{p.name}</th>)}</tr></thead>
          <tbody>{rows.map(([title, cell]) => <tr key={title} className="border-t border-line align-top"><th scope="row" className="py-2 pr-2 text-left text-xs font-normal text-muted">{title}</th><td className="overflow-hidden py-2 pr-3">{cell(d.a)}</td><td className="overflow-hidden py-2 pr-1">{cell(d.b)}</td></tr>)}</tbody></table>
        {d.inside && <p className="mt-4 text-[0.8125rem]">{say("beside.one-of-them-lies-inside-the")}</p>}
        {between(say("beside.uses", d.a.name, d.b.name), d.a_to_b)}{between(say("beside.uses", d.b.name, d.a.name), d.b_to_a)}
        <section className="mt-5 border-t border-line pt-4"><h3 className="text-[0.8125rem] font-semibold">{say("beside.both-rely-on")}</h3>{d.shared.length ? <ul className="mt-1">{d.shared.map((p) => <li key={p}><button type="button" onClick={() => openCode(p, 1)} className="block max-w-full truncate py-0.5 font-mono text-xs hover:underline">{p}</button></li>)}{d.shared_total > d.shared.length && <li className="text-xs text-faint">{rich("beside.more", num(d.shared_total - d.shared.length))}</li>}</ul> : <p className="text-[0.8125rem] text-muted">{say("beside.nothing-in-common-was-found")}</p>}</section>
        {d.limits.map((x) => <p key={x} className="mt-4 text-xs text-faint">{x}</p>)}
      </>}
    </aside>
  );
}

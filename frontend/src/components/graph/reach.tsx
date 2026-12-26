"use client";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { ErrorState, SkeletonText, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { More, Place } from "@/components/workspace/shared";
import { plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Reach } from "@/lib/types";

type Path = Reach["paths"][number];
const FROM: Record<string, string> = { request: "a web request", form: "a form", input: "input to the program", environment: "an environment variable", file: "a file", database: "the database", network: "the network" };
const TO: Record<string, string> = { database: "the database", network: "a request it sends", response: "the answer", file: "a file name or file", process: "another program", page: "a page" };
const GROUPS: { id: Path["verdict"]; title: string; about: string }[] = [
  { id: "part of the text", title: "Becomes part of the text", about: "The value is joined into a statement, an address or a page as text. These are worth reading." },
  { id: "not known", title: "Not known", about: "The source does not show how the value is used at the end. This says nothing for or against it." },
  { id: "kept apart", title: "Kept apart", about: "The value is handed over separately, or was made harmless on the way." },
];

/** Values from outside, and the places they arrive at. */
export function ReachView({ repo, at }: { repo: string; at?: { path: string; line: number } }) {
  const q = useRepoData<Reach>(repo, "reach", at ? { path: at.path, line: at.line } : undefined), d = q.data;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <><p role="status" className="mb-3 text-[0.8125rem] text-muted">Following the values. This can take a few seconds.</p><SkeletonText lines={5} /></>;
  if (!d.supported) return <p className="text-[0.8125rem] text-muted">{d.reason || "This language is not covered yet."}</p>;
  return (
    <div data-testid="reach">
      <p data-testid="reach-notice" className="border-l-2 border-line-strong pl-3 text-[0.8125rem] text-muted">{d.notice}</p>
      {!d.paths.length && <p className="mt-4 text-[0.8125rem]">No value from outside was found to arrive at a database, a file, another program, the network or a page{at ? " from here" : ""}.</p>}
      {d.paths.length > 0 && !d.paths.some((p) => p.verdict === "part of the text") && <p className="mt-4 text-[0.8125rem]">None of the {plural(d.paths.length, "path")} found joins a value into a statement, an address or a page as text.</p>}
      {GROUPS.map((g) => {
        const list = d.paths.filter((p) => p.verdict === g.id);
        if (!list.length) return null;
        const body = <><p className="mb-1.5 text-xs text-muted">{g.about}</p><More items={list} first={8}>{(p, i) => <PathRow key={i} p={p} />}</More></>;
        return g.id === "part of the text" ? <section key={g.id} className="mt-5"><h3 className="text-[0.8125rem] font-semibold">{g.title} <span className="font-normal text-faint">{list.length}</span></h3>{body}</section>
          : <details key={g.id} className="mt-4"><summary className="w-fit rounded-sm text-[0.8125rem] font-semibold">{g.title} <span className="font-normal text-faint">{list.length}</span></summary><div className="mt-1">{body}</div></details>;
      })}
      <div className="mt-5 grid gap-1 text-xs text-muted">{d.limits.map((t, i) => <p key={i}><Inline text={t} /></p>)}{d.truncated && <p>There are more paths than can be listed here.</p>}</div>
    </div>
  );
}

function PathRow({ p }: { p: Path }) {
  const [on, setOn] = useState(false), Icon = on ? ChevronDown : ChevronRight, said = p.cleaned || p.note;
  return (
    <div data-testid="reach-path" data-verdict={p.verdict} className="border-b border-line last:border-0">
      <div className="flex items-start gap-2 py-1.5">
        <button type="button" aria-expanded={on} onClick={() => setOn(!on)} className="flex min-w-0 flex-1 items-start gap-1.5 rounded-sm px-1 text-left hover:bg-hover"><Icon className="mt-0.5 size-3.5 shrink-0 text-faint" aria-hidden />
          <span className="min-w-0"><span className="block text-[0.8125rem]"><code className="ic">{p.source.text}</code> from {FROM[p.source.kind] ?? "outside"} reaches {TO[p.sink.kind] ?? p.sink.kind}</span><span className="block truncate text-2xs text-faint">{where(p.source.path, p.source.line)} to {where(p.sink.path, p.sink.line)}, {plural(p.steps.length, "step")}</span></span></button>
        <span className="shrink-0 pt-0.5"><Sure certainty={p.certainty} /></span>
      </div>
      {on && <div className="pb-2 pl-5">{said && <p className="mb-1 text-xs text-muted"><Inline text={said} /></p>}
        <ol className="border-l border-line-strong pl-3">{p.steps.map((s) => <li key={s.id}><Place symbol={s.symbol} path={s.path} start={s.line} end={s.line} title={<code className="line-clamp-2 text-xs font-normal break-all">{s.text}</code>} note={`${s.symbol.name ? `${s.symbol.name}, ` : ""}${where(s.path, s.line)}`} /></li>)}
          <li><Place path={p.sink.path} start={p.sink.line} end={p.sink.line} title={<code className="line-clamp-2 text-xs break-all">{p.sink.text}</code>} note={`Arrives at ${TO[p.sink.kind] ?? p.sink.kind}, ${where(p.sink.path, p.sink.line)}`} /></li></ol></div>}
    </div>
  );
}

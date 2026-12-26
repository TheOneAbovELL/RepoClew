"use client";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { create } from "zustand";
import { Both } from "@/components/app/compare-page";
import { Button, ButtonLink, ErrorState, Field, Input, Sure, textareaClass } from "@/components/ui/basic";
import { Address, doubtOf, More, Place } from "@/components/workspace/shared";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { titleOf } from "@/lib/discover";
import { num, plural, where } from "@/lib/format";
import { repoHref } from "@/lib/links";
import { useRepo, useRepoData } from "@/lib/hooks";
import type { DiffImpact, Pull } from "@/lib/types";
import { Levels, RiskNote } from "./impact";

const MOST = 600_000;
/** Kept while the page lives, so that the map can draw it. It is never stored. */
export const usePasted = create<{ repo: string; text: string; result: DiffImpact | null }>(() => ({ repo: "", text: "", result: null }));
export const pastedPaths = (d: DiffImpact) => ({ near: d.files.filter((f) => f.change !== "added").map((f) => f.path), far: [...new Set((d.levels ?? []).filter((l) => l.level !== "uncertain").flatMap((l) => l.items.map((i) => i.path)))] });
const CHANGE: Record<string, string> = { body: "Code inside changed", signature: "Called in another way", removed: "Removed" }, HOW: Record<string, string> = { changed: "is changed itself", direct: "calls it", request: "sends a request to it", indirect: "reaches it through other code" };

/** Paste a change that is not imported yet, and see what it can break. */
export function Pasted({ repo }: { repo: string }) {
  const info = useRepo(repo), kept = usePasted(), mine = kept.repo === repo, [text, setText] = useState(mine ? kept.text : ""), d = mine ? kept.result : null;
  const run = useMutation({ mutationFn: () => api.post<DiffImpact>(`/repositories/${repo}/impact/diff`, { diff: text }), onSuccess: (result) => usePasted.setState({ repo, text, result }) }), long = text.length > MOST;
  const [pull, setPull] = useState(""), open = useRepoData<{ repository: string; pulls: Pull[] }>(repo, "pulls", undefined, { enabled: info.data?.source === "github" });
  const read = useMutation({ mutationFn: (which: string) => api.post<DiffImpact>(`/repositories/${repo}/impact/pull`, { pull: which }), onSuccess: (result) => usePasted.setState({ repo, text: "", result }) }), failed = read.isError ? read.error : run.isError ? run.error : null, working = run.isPending || read.isPending;
  return (
    <div data-testid="pasted">
      <h2 className="text-base font-semibold">What would this change reach?</h2>
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (pull.trim()) { run.reset(); read.mutate(pull.trim()); } }}>
        <div className="min-w-64 flex-1"><Field label="A pull request on GitHub" htmlFor="pull"><Input id="pull" data-testid="pull-input" value={pull} maxLength={300} placeholder={info.data?.source === "github" ? "Its number or address" : "https://github.com/owner/name/pull/12"} onChange={(e) => setPull(e.target.value)} /></Field></div>
        <Button type="submit" variant="primary" busy={read.isPending} disabled={!pull.trim()} data-testid="pull-run">Read it</Button>
      </form>
      {(open.data?.pulls.length ?? 0) > 0 && <ul className="mt-2" data-testid="pull-list">{open.data!.pulls.slice(0, 8).map((x) => <li key={x.number}><button type="button" disabled={working} onClick={() => { setPull(String(x.number)); run.reset(); read.mutate(String(x.number)); }} className="-mx-2 flex w-[calc(100%+1rem)] items-baseline gap-2 rounded-md px-2 py-1.5 text-left text-[0.8125rem] hover:bg-hover"><span className="font-mono text-xs text-faint">#{x.number}</span><span className="min-w-0 flex-1 truncate">{x.title}</span><span className="text-xs text-faint">{x.author}{x.draft && ", draft"}</span></button></li>)}</ul>}
      <p className="mt-6 text-[0.8125rem] text-muted">Or paste the output of <code className="ic">git diff</code>. It is read against the version shown here, and not kept.</p>
      <form className="mt-3" onSubmit={(e) => { e.preventDefault(); read.reset(); run.mutate(); }}>
        <textarea data-testid="pasted-diff" aria-label="The change, as a unified diff" spellCheck={false} rows={d ? 4 : 12} value={text} onChange={(e) => setText(e.target.value)} placeholder={"diff --git a/src/app.py b/src/app.py\n@@ -10,7 +10,7 @@"} className={cx(textareaClass, "font-mono leading-relaxed")} />
        <div className="mt-2 flex items-center gap-3"><Button type="submit" variant="primary" busy={run.isPending} disabled={!text.trim() || long} data-testid="pasted-run">See what it reaches</Button>{long && <p className="text-xs text-danger">That is {num(text.length)} characters. The limit is {num(MOST)}. Paste it in parts.</p>}</div>
      </form>
      {failed && <ErrorState className="mt-5" title="This change could not be read" error={failed} />}
      {d?.pull && !working && !failed && <div data-testid="pull-about" className="mt-6 border-l-2 border-accent pl-3 text-[0.8125rem]"><a href={d.pull.address} target="_blank" rel="noreferrer noopener" className="font-medium underline underline-offset-3">{d.pull.title}</a><p className="text-muted">{d.pull.repository} #{d.pull.number} by {d.pull.author}, {d.pull.state}</p>{!d.pull.own && <p className="mt-1">This belongs to another repository than the one shown here.</p>}{d.pull.own && !d.pull.same_base && <p className="mt-1">It starts from another commit than the version stored here. Lines that no longer match are listed as unknown.</p>}</div>}
      {d && !working && !failed && (d.supported ? <Result repo={repo} d={d} /> : <p className="mt-5 text-muted">{d.reason || "This is not a change that can be read."}</p>)}
    </div>
  );
}

const Part = ({ title, children, testid }: { title: string; children: React.ReactNode; testid?: string }) => <section data-testid={testid} className="mt-7"><h3 className="mb-1.5 text-[0.8125rem] font-semibold">{title}</h3>{children}</section>;
function Result({ repo, d }: { repo: string; d: DiffImpact }) {
  const strange = d.files.filter((f) => !f.known || f.reason);
  return (
    <div data-testid="pasted-result" className="mt-7 border-t border-line pt-6">
      <RiskNote risk={d.risk} />
      <ButtonLink size="sm" data-testid="impact-on-map" href={repoHref("architecture", repo, { view: "map", mark: "pasted:1" })}>Show on the map</ButtonLink>
      <Part title={d.unknown.length ? `What could not be judged, ${num(d.unknown.length)}` : "What could not be judged"} testid="pasted-unknown">{d.unknown.length ? <More items={d.unknown} first={5}>{(u, i) => <Place key={i} path={u.path} start={u.line} end={u.line} title={<span className="font-normal">{u.text}</span>} note={u.line ? where(u.path, u.line) : `${where(u.path)}, the whole file`} />}</More> : <p className="text-[0.8125rem] text-muted">Everything in it could be related to this version.</p>}{strange.length > 0 && <ul className="mt-2 grid gap-0.5 text-xs text-muted">{strange.map((f) => <li key={f.path}><span className="font-mono">{f.path}</span>: {f.reason || "not in this version"}</li>)}</ul>}</Part>
      {d.calls.length > 0 && <Part title="Places that no longer fit" testid="pasted-calls"><More items={d.calls} first={8}>{(c, i) => <Place key={i} symbol={c.caller} path={c.path} start={c.line} end={c.line} title={<span className="font-normal">{c.text}</span>} note={`${c.test ? "test, " : ""}${where(c.path, c.line)}`} below={c.code && <code className="line-clamp-2 text-xs break-all">{c.code}</code>} aside={<Sure certainty={c.certainty} />} />}</More></Part>}
      {d.symbols.length > 0 && <Part title="Functions and types it touches"><More items={d.symbols} first={8} className="sheet divide-y divide-line [&>*]:px-4">{(s, i) => <div key={i} className="py-2"><Place symbol={s.symbol} path={s.symbol.path} start={s.symbol.start} end={s.symbol.end} title={s.symbol.name} note={`${CHANGE[s.change] ?? s.change}, ${where(s.symbol.path, s.lines[0])}`} />{s.change === "signature" && <Both before={s.before} after={s.after} />}</div>}</More></Part>}
      {d.outside.length > 0 && <Part title="Changed lines outside functions"><More items={d.outside} first={4}>{(o, i) => <Place key={i} path={o.path} start={o.line} end={o.line} title={<code className="text-xs font-normal break-all">{o.text}</code>} note={where(o.path, o.line)} />}</More></Part>}
      {d.flows.length > 0 && <Part title="What the program does that passes through it"><ul className="grid gap-0.5">{d.flows.slice(0, 10).map((f) => <li key={f.id}><Place symbol={f.symbol} path={f.path} start={f.symbol.start ?? f.line} end={f.symbol.end ?? f.line} title={titleOf(f).name} note={f.at?.length ? `step ${f.at.slice(0, 3).join(", ")} of ${f.length + f.more}` : where(f.path, f.line)} aside={<Sure certainty={f.certainty} />} /></li>)}</ul>{d.flows_total > Math.min(10, d.flows.length) && <p className="text-xs text-muted">{num(d.flows_total)} in all.</p>}</Part>}
      {d.endpoints.length > 0 && <Part title="Web addresses"><More items={d.endpoints} first={6}>{(e, i) => <Place key={i} path={e.file} start={e.line} end={e.line} title={<Address method={e.method} path={e.path} doubt={doubtOf(e)} />} text={e.why} />}</More></Part>}
      <Part title="What it reaches"><Levels list={d.levels} name="this change" /></Part>
      <Part title="Tests worth running">{d.tests.length ? <More items={d.tests} first={8}>{(x) => <Place key={x.path} path={x.path} start={0} end={0} title={<span className="font-mono text-xs">{x.path}</span>} note={`${HOW[x.how] ?? x.how}${x.names.length ? `: ${x.names.slice(0, 4).join(", ")}` : ""}`} />}</More> : <p className="text-[0.8125rem] text-muted">No test was found that reaches it.</p>}</Part>
      <ul className="mt-6 grid gap-1 text-xs text-muted">{d.limits.map((l, i) => <li key={i}>{l}</li>)}{d.truncated && <li>There is more than can be listed here.</li>}<li>Read against version {d.version}. Line numbers are those of that version.</li></ul>
      <p className="sr-only" role="status">{plural(d.symbols.length, "function or type is", "functions and types are")} touched.</p>
    </div>
  );
}

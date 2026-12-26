"use client";
import { say } from "@/lib/say";
import Link from "next/link";
import { useState } from "react";
import { Empty, ErrorState, pill, SearchInput, SkeletonText, Sure } from "@/components/ui/basic";
import { symbolProps } from "@/components/ui/symbol-menu";
import { Address } from "@/components/workspace/shared";
import { num, plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { Access } from "@/lib/types";
import type { Go } from "./architecture-page";

const STATES = [["none found", say("access.no-check-found")], ["checked", say("access.checked-before-the-answer")], ["inside", say("access.asked-while-answering")]] as const;
const KIND = { "sign-in": say("access.who-is-there"), permission: say("access.what-they-may-do") } as const;

/** Which addresses ask who is there. A route without a check is listed as "none found" and never called open. */
export function AccessView({ repo, go }: { repo: string; go: Go }) {
  const q = useRepoData<Access>(repo, "access"), [state, setState] = useState(""), [check, setCheck] = useState(""), [text, setText] = useState(""), d = q.data;
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-6"><SkeletonText lines={8} /></div>;
  if (!d.routes.length && !d.ways.length) return <Empty className="px-6" title={say("access.nothing-about-signing-in-was-recognised")}>{say("access.this-view-lists-web-addresses-and")}</Empty>;
  const shown = d.routes.filter((r) => (!state || r.state === state) && (!check || r.checks.some((c) => c.name === check)) && `${r.method} ${r.path}`.toLowerCase().includes(text.trim().toLowerCase()));
  return (
    <div data-testid="access" className="flex min-h-0 flex-1 gap-2 max-md:flex-col max-md:overflow-y-auto md:px-2 md:pb-2">
      <aside className="shrink-0 border-line bg-panel p-5 text-[0.8125rem] max-md:border-b md:w-80 md:overflow-y-auto md:rounded-xl md:border">
        {d.checks.length > 0 && <section><h2 className="font-semibold">{say("access.what-does-the-asking")}</h2><p className="mt-0.5 mb-2 text-muted">{say("access.choose-one-to-see-where-it")}</p>
          <ul>{d.checks.slice(0, 14).map((c) => <li key={`${c.name}${c.path}${c.line}`}><button type="button" aria-pressed={check === c.name} data-testid="access-check" onClick={() => setCheck(check === c.name ? "" : c.name)} className={`block w-full rounded-md px-2.5 py-1.5 text-left ${check === c.name ? "bracketed" : "hover:bg-hover"}`}><span className="flex items-baseline justify-between gap-2"><span className="truncate font-mono text-xs font-medium" {...symbolProps(c.symbol)}>{c.name}</span><span className="shrink-0 text-xs text-faint">{plural(c.routes, "address", "addresses")}</span></span><span className="block text-xs text-muted">{c.text || say("access.asks-judging-by-its-name", KIND[c.kind])}</span></button></li>)}</ul></section>}
        {d.ways.map((w) => <section key={w.what} className="mt-6"><h2 className="mb-1 font-semibold">{w.what}</h2><ul>{w.places.map((p) => <li key={`${p.path}${p.line}`}><Link href={codeHref(repo, p.path, p.line, p.symbol.end)} className="-mx-2 block rounded-md px-2 py-1 hover:bg-hover"><span className="block truncate font-mono text-xs">{p.name}</span><span className="block truncate text-xs text-faint">{where(p.path, p.line)}</span></Link></li>)}</ul></section>)}
      </aside>
      <div className="min-w-0 flex-1 border-line bg-bg p-5 md:overflow-y-auto md:rounded-xl md:border md:p-8">
        <div className="mx-auto max-w-3xl min-[1600px]:max-w-4xl">
          <h2 className="text-base font-semibold">{say("access.who-may-ask-for-what")}</h2>
          <p className="mt-1 mb-4 max-w-prose text-muted">{d.limits[0]}</p>
          <div className="mb-4 flex flex-wrap items-center gap-2">{STATES.map(([id, label]) => (d.counts[id] ?? 0) > 0 && <button key={id} type="button" aria-pressed={state === id} data-testid={`access-${id.replace(" ", "-")}`} className={pill(state === id)} onClick={() => setState(state === id ? "" : id)}>{label} {num(d.counts[id]!)}</button>)}</div>
          {d.routes.length > 12 && <SearchInput className="mb-3" value={text} onChange={(e) => setText(e.target.value)} aria-label={say("access.filter-addresses")} placeholder={say("access.filter-addresses")} />}
          {!shown.length && <Empty title={say("access.no-address-fits-this-choice")}>{say("access.take-back-one-of-the-filters")}</Empty>}
          <ul className="divide-y divide-line border-y border-line">{shown.map((r) => <li key={`${r.method} ${r.path} ${r.at.path} ${r.at.line}`} data-testid="access-route" data-state={r.state} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2.5"><span className="w-14 shrink-0 font-mono text-2xs text-faint">{r.method}</span>
            <Link href={codeHref(repo, r.symbol.path ?? r.at.path, r.symbol.start ?? r.at.line, r.symbol.end)} className="min-w-0 flex-1 truncate font-mono text-[0.8125rem] hover:underline">{r.note ? <Address path={r.path} doubt={r.note} /> : r.path}</Link>
            <span className="flex flex-wrap items-center gap-x-3 text-xs">{r.checks.length ? r.checks.map((c) => <span key={c.name} className="inline-flex items-center gap-1.5"><Link href={codeHref(repo, c.path, c.line)} title={c.how} className="font-mono underline decoration-line-strong underline-offset-3">{c.name}</Link>{c.certainty === "inferred" && <Sure certainty="inferred" provenance={c.how} />}</span>) : <span className="text-muted">{say("access.no-check-found")}</span>}{r.symbol.id && <button type="button" className="text-muted underline underline-offset-3 hover:text-text" onClick={() => go("flow", r.symbol.id!)}>{say("access.follow")}</button>}</span></li>)}</ul>
          {d.limits.slice(1).map((x) => <p key={x} className="mt-3 text-xs text-faint">{x}</p>)}
        </div>
      </div>
    </div>
  );
}

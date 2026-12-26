"use client";
import { rich, say } from "@/lib/say";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { LINK_LEVEL } from "@/lib/across";
import { plural, where } from "@/lib/format";
import { useProjects } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { CrossImpact } from "@/lib/types";

/** What a change reaches in the other repositories of the project. */
export function Across({ repo, symbol, path }: { repo: string; symbol?: number; path?: string }) {
  const project = useProjects().data?.find((p) => p.repositories.some((r) => r.id === repo)), several = (project?.repositories.length ?? 0) > 1;
  const q = useQuery({ queryKey: ["project", project?.id, "impact", repo, symbol, path], queryFn: ({ signal }) => api.get<CrossImpact>(`/projects/${project!.id}/impact`, { repository: repo, ...(symbol ? { symbol_id: symbol } : { path: path! }) }, signal), enabled: several && !!(symbol || path) }), d = q.data;
  if (!several) return null;
  return (
    <section data-testid="impact-across" className="mt-8 border-t border-line pt-5">
      <h3 className="font-semibold">{say("across.in-other-repositories")}</h3>
      {q.isError ? <p className="mt-1 text-[0.8125rem] text-muted">{rich("across.this-could-not-be-worked-out", <button type="button" className="underline underline-offset-3" onClick={() => void q.refetch()}>{say("across.try-again")}</button>)}</p> : !d ? <p role="status" className="mt-1 animate-pulse-soft text-[0.8125rem] text-muted">{say("across.following-the-connections")}</p> : <>
        {!d.repositories.length && <p className="mt-1 text-[0.8125rem] text-muted">{say("across.no-proven-way-leads-from-here")}</p>}
        {d.repositories.map((r) => <section key={r.repository.id} className="mt-4"><h4 className="text-[0.8125rem] font-medium">{r.repository.name} <span className="font-normal text-faint">{plural(r.total, "place")}</span></h4><ul className="mt-1 divide-y divide-line">{r.items.map((x, i) => <li key={i} className="py-2 text-[0.8125rem]"><p className="flex items-baseline justify-between gap-3"><Link href={codeHref(r.repository.id, x.path, x.line)} className="min-w-0 truncate font-medium hover:underline">{x.symbol?.name ?? where(x.path, x.line)}</Link><span title={LINK_LEVEL[x.level][1]} className="shrink-0 text-2xs text-faint">{LINK_LEVEL[x.level][0]}</span></p><p className="text-muted">{x.why}</p>{x.through.length > 0 && <p className="text-xs text-faint">{rich("across.by-way-of", x.through.map((t) => t.name || t.how).join(", then "))}</p>}</li>)}</ul></section>)}
        {[...d.unknown, ...d.limits].map((x) => <p key={x} className="mt-3 text-xs text-faint">{x}</p>)}
      </>}
    </section>
  );
}

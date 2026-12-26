"use client";
import { rich, say } from "@/lib/say";
import { ArrowUpRight, ChevronRight, CornerLeftUp } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorState, Help, SkeletonText } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { LayerTile } from "@/components/ui/glyph";
import { More } from "@/components/workspace/shared";
import { isMissing } from "@/lib/api";
import { where } from "@/lib/format";
import { useAi, useRepo, useRepoData } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { Summary, SummaryLevel } from "@/lib/types";

/** A long path loses its beginning, never the part that tells it from its neighbours. */
function Path({ of }: { of: string }) {
  const cut = of.lastIndexOf("/") + 1;
  return <span className="flex min-w-0 font-mono text-[0.8125rem]" title={of}><span className="truncate text-muted">{of.slice(0, cut)}</span><span className="max-w-full shrink-0 truncate">{of.slice(cut)}</span></span>;
}

export const PROVENANCE: Record<Summary["provenance"], string> = {
  documentation: say("summary-drill.taken-from-documentation-or-comments-in"),
  structure: say("summary-drill.worked-out-from-the-structure-of"),
  name: say("summary-drill.guessed-from-a-name-only-the"),
  ai: say("summary-drill.written-by-the-ai-provider"),
};
const LEVEL_NAME: Record<SummaryLevel, string> = { repository: "Repository", module: "Folder", file: "File", symbol: "Symbol" };
type Step = { level: SummaryLevel; key: string };

/** Repository, folder, file, symbol: one step at a time, each with the facts it rests on. */
export function SummaryDrill({ repo, start = { level: "repository", key: "" }, short, wrap, layers }: { repo: string; /** The layer of each folder, for its colour. */ layers?: ReadonlyMap<string, string>; /** The page already says what the repository is, so the first step is only the list. */ short?: boolean; start?: Step; wrap?: (children: React.ReactNode) => React.ReactNode }) {
  const [at, setAt] = useState<Step>(start), [written, setWritten] = useState("");
  const info = useRepo(repo), ai = useAi(), id = `${at.level}:${at.key}`, canAi = !!info.data?.ai_enabled && ai.configured;
  // Browsing never spends AI tokens: the provider is asked for one summary at a time, on request.
  const q = useRepoData<Summary>(repo, "summary", { level: at.level, key: at.key, ai: canAi && written === id ? "true" : "false" }, { keep: true });
  if (q.isError && isMissing(q.error)) return null; // The server does not offer summaries.
  const s = q.data;
  // Leave out facts that only repeat the summary or the list below it.
  const facts = (s?.facts ?? []).filter((f) => !s!.summary.includes(f.text) && !s!.children.some((c) => f.text.startsWith(`${c.title}:`)));
  const listOnly = short && s?.level === "repository";
  const body = q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !s ? <SkeletonText /> : (
    <div className="@container" data-testid="repo-summary" data-level={s.level} aria-busy={q.isPlaceholderData}>
      {!listOnly && <><div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {s.parent && <button type="button" onClick={() => setAt(s.parent!)} className="flex min-w-0 items-center gap-1 rounded-sm text-[0.8125rem] text-muted hover:text-text"><CornerLeftUp className="size-3.5 shrink-0" /><span className="truncate">{s.parent.title}</span></button>}
        {s.parent && <ChevronRight className="size-3.5 text-faint" aria-hidden />}
        <h3 className="min-w-0 font-medium break-all">{s.title}</h3><span className="text-xs text-faint">{LEVEL_NAME[s.level]}</span>
      </div>
      <p className="mt-2 max-w-prose"><Inline text={s.summary} /> <span className="inline-block translate-y-0.5"><Help>{PROVENANCE[s.provenance]}</Help></span></p>
      </>}
      {s.notice && <p className="mt-1 text-xs text-muted">{s.notice}</p>}
      {canAi && s.provenance !== "ai" && <Button size="sm" className="mt-2" busy={q.isFetching && written === id} onClick={() => setWritten(id)}>{rich("summary-drill.have-summarise-this", ai.label)}</Button>}
      {!listOnly && facts.length > 0 && (
        <ul className="mt-3 grid gap-1 border-l border-line pl-3 text-[0.8125rem] text-muted">
          {facts.map((f, i) => <li key={i}><Inline text={f.text} />{f.path && <> <Link href={codeHref(repo, f.path, f.line)} title={f.path} className="inline-flex items-center rounded-sm text-text underline decoration-line-strong underline-offset-3">{where(f.path, f.line)}<ArrowUpRight className="size-3" /></Link></>}</li>)}
        </ul>
      )}
      {s.children.length > 0 && (
        <More key={id} items={s.children} as="ol" className="sheet mt-4 divide-y divide-line first:mt-0">
          {(c) => (
            <li key={`${c.level}:${c.key}`}>
              <button type="button" onClick={() => setAt(c)} className="grid w-full gap-x-4 px-2 py-2.5 text-left -outline-offset-2 transition-colors hover:bg-hover/70 @xl:grid-cols-[minmax(0,15rem)_1fr_auto] @xl:items-center">
                <span className="flex min-w-0 items-center gap-2.5 [&>svg]:size-4 [&>svg]:shrink-0"><LayerTile plain layer={layers?.get(c.level === "module" ? c.key : c.key.split("/").slice(0, -1).join("/")) ?? ""} path={c.level === "file" ? c.title : undefined} kind={c.level === "symbol" ? "symbol" : "folder"} className="size-4" /><Path of={c.title} /></span><span className="text-[0.8125rem] text-muted"><Inline text={c.summary} /></span><ChevronRight className="hidden size-4 self-center text-faint @xl:block" />
              </button>
            </li>
          )}
        </More>
      )}
    </div>
  );
  return <>{wrap ? wrap(body) : body}</>;
}

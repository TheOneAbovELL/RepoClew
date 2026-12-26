"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ButtonLink, ErrorState, segment, segments, SkeletonText } from "@/components/ui/basic";
import { toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { lineLabel } from "@/lib/selection";
import { useRepoData } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { Learning, LearnStep } from "@/lib/types";
import { hrefOf, Reader } from "./parts";

const SHORT: Record<string, string> = { start: say("home.from-zero"), architecture: say("home.how-it-is-built"), feature: say("home.one-feature"), contribute: say("home.a-first-change"), frameworks: say("home.its-frameworks") };

/** Where a person begins, where they were, and what they kept. */
export function LearnHome({ repo, name }: { repo: string; name: string }) {
  const q = useRepoData<Learning>(repo, "learning"), client = useQueryClient(), [picked, setPicked] = useState(""), d = q.data;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText lines={10} />;
  const path = d.paths.find((p) => p.key === picked) ?? d.paths[0], next = path?.steps.find((s) => !s.done), done = path?.steps.filter((s) => s.done).length ?? 0;
  const patch = (f: (x: Learning) => Learning) => client.setQueryData<Learning>(["repo", repo, "learning", {}], (x) => x && f(x));
  const mark = async (s: LearnStep, on: boolean) => { patch((x) => ({ ...x, paths: x.paths.map((p) => ({ ...p, steps: p.steps.map((y) => (y.key === s.key ? { ...y, done: on } : y)) })) })); try { await api.put(`/repositories/${repo}/learning/steps/${encodeURIComponent(s.key)}`, { done: on }); } catch (e) { toastError(e); void q.refetch(); } };
  return (
    <div data-testid="learn-home">
      <div className="flex flex-wrap items-end justify-between gap-5"><div className="min-w-0"><h1 className="text-[2rem] leading-[1.15] font-bold tracking-[-0.02em]">{rich("home.learn", name)}</h1><p className="mt-1.5 max-w-prose text-[0.9375rem] text-muted">{say("home.choose-who-the-explanations-are-for")}</p></div><Reader className="w-full max-w-96" /></div>
      {d.resume && <p className="mt-6 flex flex-wrap items-center gap-x-3 gap-y-1 border-l-2 border-marker pl-3.5"><span className="text-muted">{say("home.you-were-at")}</span><Link href={hrefOf(repo, d.resume)} data-testid="learn-resume" className="font-medium underline decoration-line-strong underline-offset-3">{d.resume.title}</Link></p>}
      {path && <section className="mt-9">
        {d.paths.length > 1 && <div role="radiogroup" aria-label={say("home.what-you-want-to-do")} onKeyDown={arrows()} className={cx(segments, "mb-6 flex w-fit max-w-full flex-wrap")}>{d.paths.map((p) => <button key={p.key} type="button" role="radio" aria-checked={p === path} tabIndex={p === path ? 0 : -1} data-testid={`path-${p.key}`} onClick={() => setPicked(p.key)} className={cx(segment(p === path), "px-3 py-1.5 text-[0.8125rem]")}>{SHORT[p.key] ?? p.title}</button>)}</div>}
        <h2 className="font-display text-[1.375rem] font-semibold">{path.title}</h2>
        <div className="flex flex-wrap items-center justify-between gap-4"><p className="mt-0.5 max-w-prose text-muted">{path.for}</p>{next && <ButtonLink variant="primary" href={hrefOf(repo, next)} data-testid="path-next">{done ? say("home.go-on") : say("home.begin")}: <span className="max-w-64 truncate">{next.title}</span><ArrowRight className="size-4 shrink-0" /></ButtonLink>}</div>
        {/* The thread is gold as far as this person has followed it, and ringed at the knot to tie next. */}
        <ol className="mt-5" data-testid="path-steps">{path.steps.map((s, i) => (
          <li key={s.key} className="relative grid grid-cols-[1.75rem_minmax(0,1fr)_auto] gap-x-3 pb-5 last:pb-0">
            {i < path.steps.length - 1 && <span aria-hidden className={cx("absolute top-8 bottom-0 left-[0.8125rem] w-0.5 rounded-full", s.done ? "bg-thread" : "bg-line")} />}
            <button type="button" role="checkbox" aria-checked={s.done} aria-label={`${s.title}: ${s.done ? "done" : "not done"}`} onClick={() => void mark(s, !s.done)} className={cx("mt-0.5 flex size-[1.6875rem] items-center justify-center rounded-full border-2 text-xs tabular-nums", s.done ? "border-thread bg-thread text-bg" : s === next ? "border-thread font-semibold text-text shadow-[0_0_0_4px_var(--marker-wash)]" : "border-line-strong/60 text-muted hover:border-line-strong")}>{s.done ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}</button>
            <div className="min-w-0 pt-0.5"><Link href={hrefOf(repo, s)} data-testid="path-step" data-kind={s.kind} className="font-medium hover:underline">{s.title}</Link><p className="max-w-prose text-[0.8125rem] text-muted">{s.why}</p></div>
            <span className="pt-1 text-xs text-faint">{rich("home.min", s.minutes)}</span>
          </li>
        ))}</ol>
      </section>}
      {(d.bookmarks.length > 0 || d.recent.length > 1) && <div className="mt-12 grid grid-cols-1 gap-10 border-t border-line pt-7 md:grid-cols-2">
        {d.bookmarks.length > 0 && <section><h2 className="font-display text-[1.0625rem] font-semibold">{say("home.kept-for-later")}</h2><p className="mb-1 text-xs text-faint">{say("home.from-your-notes-which-you-can")}</p><ul>{d.bookmarks.slice(0, 8).map((b) => <li key={b.id} className="flex items-start gap-1 border-b border-line py-2 last:border-0"><Link href={codeHref(repo, b.path, b.line, b.end)} className="min-w-0 flex-1"><span className="block truncate font-medium hover:underline">{b.title}</span><span className="block truncate font-mono text-2xs text-faint">{b.path}, {lineLabel(b.line, b.end).toLowerCase()}</span></Link></li>)}</ul></section>}
        {d.recent.length > 1 && <section><h2 className="mb-2 font-display text-[1.0625rem] font-semibold">{say("home.recently-explored")}</h2><ul>{d.recent.slice(0, 8).map((r, i) => <li key={i} className="border-b border-line py-2 last:border-0"><Link href={hrefOf(repo, r)} className="block truncate hover:underline">{r.title}</Link></li>)}</ul></section>}
      </div>}
    </div>
  );
}

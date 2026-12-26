"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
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

/** Where a person begins, where they were, and what they kept. On a wide screen what was kept, and `aside`, stand beside the path. */
export function LearnHome({ repo, name, aside }: { repo: string; name: string; aside?: ReactNode }) {
  const q = useRepoData<Learning>(repo, "learning"), client = useQueryClient(), [picked, setPicked] = useState(""), d = q.data;
  // What stands beside the path does not wait for it.
  if (!d) return <div>{q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : <SkeletonText lines={10} />}{aside}</div>;
  const path = d.paths.find((p) => p.key === picked) ?? d.paths[0], next = path?.steps.find((s) => !s.done), done = path?.steps.filter((s) => s.done).length ?? 0;
  const patch = (f: (x: Learning) => Learning) => client.setQueryData<Learning>(["repo", repo, "learning", {}], (x) => x && f(x));
  const mark = async (s: LearnStep, on: boolean) => { patch((x) => ({ ...x, paths: x.paths.map((p) => ({ ...p, steps: p.steps.map((y) => (y.key === s.key ? { ...y, done: on } : y)) })) })); try { await api.put(`/repositories/${repo}/learning/steps/${encodeURIComponent(s.key)}`, { done: on }); } catch (e) { toastError(e); void q.refetch(); } };
  const minutes = (p: Learning["paths"][number]) => p.steps.reduce((n, x) => n + x.minutes, 0);
  return (
    <div data-testid="learn-home" className="xl:grid xl:grid-cols-[minmax(0,1fr)_20rem] xl:gap-10 2xl:grid-cols-[minmax(0,1fr)_24rem] 2xl:gap-14">
      <div className="min-w-0">
        <div className="flex flex-wrap items-end justify-between gap-5"><div className="min-w-0"><h1 className="text-[1.375rem] leading-tight font-semibold">{rich("home.learn", name)}</h1><p className="mt-1.5 max-w-prose text-[0.9375rem] text-muted">{say("home.choose-who-the-explanations-are-for")}</p></div><Reader className="w-full max-w-96" /></div>
        {d.resume && <p className="mt-5 flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-muted">{say("home.you-were-at")}</span><Link href={hrefOf(repo, d.resume)} data-testid="learn-resume" className="font-medium underline decoration-line-strong underline-offset-3">{d.resume.title}</Link></p>}
        {path && <section className="mt-8">
          {d.paths.length > 1 && <><h2 className="mb-2.5 text-[0.8125rem] font-semibold max-lg:sr-only">{say("home.what-you-want-to-do")}</h2>
            <div role="radiogroup" aria-label={say("home.what-you-want-to-do")} onKeyDown={arrows()} className={cx(segments, "mb-6 flex w-fit max-w-full flex-wrap")}>{d.paths.map((p) => <button key={p.key} type="button" role="radio" aria-checked={p === path} tabIndex={p === path ? 0 : -1} data-testid={`path-${p.key}`} onClick={() => setPicked(p.key)} className={cx(segment(p === path), "px-3 py-1.5 text-[0.8125rem]")}>{SHORT[p.key] ?? p.title}</button>)}</div></>}
          <h2 className="text-base font-semibold">{path.title} <span className="text-xs font-normal text-muted">{done ? rich("home.of-done", done, path.steps.length) : rich("home.steps-min", path.steps.length, minutes(path))}</span></h2>
          <div className="flex flex-wrap items-center justify-between gap-4"><p className="mt-0.5 max-w-prose text-muted">{path.for}</p>{next && <ButtonLink variant="primary" href={hrefOf(repo, next)} data-testid="path-next">{done ? say("home.go-on") : say("home.begin")}: <span className="max-w-64 truncate">{next.title}</span><ArrowRight className="size-4 shrink-0" /></ButtonLink>}</div>
          <ol className="mt-5" data-testid="path-steps">{path.steps.map((s, i) => (
            <li key={s.key} className={cx("-mx-2 grid grid-cols-[1.5rem_minmax(0,1fr)_auto] gap-x-3 rounded-md px-2 py-2", s === next ? "selected" : "hover:bg-hover")}>
              <button type="button" role="checkbox" aria-checked={s.done} aria-label={`${s.title}: ${s.done ? "done" : "not done"}`} onClick={() => void mark(s, !s.done)} className={cx("mt-0.5 flex size-5 items-center justify-center rounded-sm border text-2xs tabular-nums", s.done ? "border-ok bg-ok text-bg" : "border-line-strong text-muted hover:text-text")}>{s.done ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}</button>
              <div className="min-w-0"><Link href={hrefOf(repo, s)} data-testid="path-step" data-kind={s.kind} className="font-medium hover:underline">{s.title}</Link><p className="max-w-[70ch] text-[0.8125rem] text-muted">{s.why}</p></div>
              <span className="pt-0.5 text-xs text-muted">{rich("home.min", s.minutes)}</span>
            </li>
          ))}</ol>
        </section>}
      </div>
      <div className="mt-12 grid content-start gap-9 border-t border-line pt-7 xl:mt-0 xl:border-t-0 xl:border-l xl:pt-1 xl:pl-10">
        {d.bookmarks.length > 0 && <section><h2 className="text-base font-semibold">{say("home.kept-for-later")}</h2><p className="mb-1 text-xs text-faint">{say("home.from-your-notes-which-you-can")}</p><ul>{d.bookmarks.slice(0, 8).map((b) => <li key={b.id} className="flex items-start gap-1 border-b border-line py-2 last:border-0"><Link href={codeHref(repo, b.path, b.line, b.end)} className="min-w-0 flex-1"><span className="block truncate font-medium hover:underline">{b.title}</span><span className="block truncate font-mono text-2xs text-faint">{b.path}, {lineLabel(b.line, b.end).toLowerCase()}</span></Link></li>)}</ul></section>}
        {d.recent.length > 1 && <section><h2 className="mb-2 text-base font-semibold">{say("home.recently-explored")}</h2><ul>{d.recent.slice(0, 8).map((r, i) => <li key={i} className="border-b border-line py-2 last:border-0"><Link href={hrefOf(repo, r)} className="block truncate hover:underline">{r.title}</Link></li>)}</ul></section>}
        {aside}
      </div>
    </div>
  );
}

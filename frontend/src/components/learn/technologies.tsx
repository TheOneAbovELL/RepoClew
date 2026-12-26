"use client";
import { say } from "@/lib/say";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { ErrorState, SkeletonText } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { cx } from "@/lib/cx";
import { plural } from "@/lib/format";
import { usePrefs, useRepoData } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import type { Technology } from "@/lib/types";
import { Reader, Source, Terms } from "./parts";

const KIND: Record<string, string> = { language: "Languages", framework: "Frameworks", library: "Libraries", database: say("technologies.stored-data"), service: "Services", tool: "Tools", platform: say("technologies.where-it-runs") };

/** What the project is made with, explained from zero, and what each part does in this repository. */
export function Technologies({ repo }: { repo: string }) {
  const level = usePrefs((s) => s.level), q = useRepoData<{ technologies: Technology[]; unknown: string[] }>(repo, "technologies", { level }, { keep: true }), asked = useSearchParams().get("id"), [all, setAll] = useState(false);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <SkeletonText lines={9} />;
  const list = q.data.technologies, t = list.find((x) => x.id === asked) ?? list[0], name = (id: string) => list.find((x) => x.id === id)?.name ?? id, shown = all ? list : list.filter((x) => x.main || x === t);
  const go = (id: string) => window.history.pushState(null, "", repoHref("learn", repo, { view: "technologies", id }));
  if (!t) return <p className="text-muted">{say("technologies.no-technology-was-recognised-with-certainty")}</p>;
  const part = (title: string, text: string) => text && <section className="border-t border-line py-5"><h3 className="mb-1.5 font-semibold">{title}</h3><p className="max-w-prose leading-relaxed"><Inline text={text} /></p></section>;
  return (
    <div data-testid="technologies">
      <div className="flex flex-wrap items-end justify-between gap-4"><div><h2 className="font-display text-[1.875rem] leading-tight font-bold tracking-[-0.02em]">{say("technologies.what-it-is-made-with")}</h2><p className="mt-1.5 max-w-prose text-muted">{say("technologies.each-part-explained-from-the-beginning")}</p></div><Reader className="w-full max-w-88" /></div>
      <div className="mt-7 grid grid-cols-1 gap-8 lg:grid-cols-[12rem_minmax(0,1fr)]">
        <nav aria-label={say("technologies.technologies")} className="max-lg:flex max-lg:flex-wrap max-lg:gap-1.5">{[...new Set(shown.map((x) => x.kind))].map((k) => <div key={k} className="lg:mb-5"><h3 className="mb-1 px-2 text-xs text-faint max-lg:hidden">{KIND[k] ?? k}</h3>{shown.filter((x) => x.kind === k).map((x) => <button key={x.id} type="button" data-testid="technology" data-id={x.id} aria-current={x === t ? "true" : undefined} onClick={() => go(x.id)} className={cx("relative block w-full rounded-md px-2 py-1.25 text-left text-[0.8125rem]", x === t ? "bg-hover font-medium before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-marker" : "text-muted hover:bg-hover hover:text-text")}>{x.name}</button>)}</div>)}
          {shown.length < list.length && <button type="button" className="px-2 text-xs text-muted underline underline-offset-3 hover:text-text" onClick={() => setAll(true)}>{plural(list.length - shown.length, "smaller part")}</button>}</nav>
        <article aria-busy={q.isPlaceholderData} className={cx("min-w-0 max-w-4xl text-[0.9375rem]", q.isPlaceholderData && "opacity-60")}>
          <h3 className="text-xl font-semibold tracking-[-0.015em]">{t.name}</h3>
          <p className="mt-2 max-w-prose leading-relaxed"><Inline text={t.what} /></p>
          <p className="mt-2 text-xs text-muted"><a href={t.docs} target="_blank" rel="noreferrer noopener" className="underline underline-offset-3 hover:text-text">{say("technologies.official-documentation", t.name)}</a></p>
          {t.analogy && <p className="mt-3 max-w-prose border-l-2 border-marker pl-3.5 text-muted">{t.analogy}</p>}
          <div className="mt-6">
            {t.role && <section className="border-t border-line py-5"><h3 className="mb-1.5 font-semibold">{say("technologies.what-it-does-here")}</h3><p className="max-w-prose leading-relaxed"><Inline text={t.role} /></p><ul className="mt-3 grid gap-1.5">{t.where.slice(0, 6).map((w, i) => <li key={i} className="flex min-w-0 items-baseline gap-3"><Source path={w.path} line={w.line} className="shrink-0" /><code className="truncate text-xs text-muted">{w.text}</code></li>)}</ul></section>}
            {part(say("technologies.why-projects-use-it"), t.why)}
            {t.works_with.length > 0 && <section className="border-t border-line py-5"><h3 className="mb-2 font-semibold">{say("technologies.what-it-works-with")}</h3><ul className="grid gap-2.5">{t.works_with.map((w) => <li key={w.id}><button type="button" onClick={() => go(w.id)} className="rounded-sm font-medium underline decoration-line-strong underline-offset-3">{name(w.id)}</button><p className="max-w-prose text-muted"><Inline text={w.how} /></p></li>)}</ul></section>}
            {part(say("technologies.without-it"), t.without)}
            {t.concepts.length > 0 && <section className="border-t border-line py-5"><h3 className="mb-3 font-semibold">{say("technologies.words-you-will-meet")}</h3><Terms items={t.concepts} /></section>}
          </div>
        </article>
      </div>
      {q.data.unknown.length > 0 && <details className="mt-8 border-t border-line pt-5 text-[0.8125rem] text-muted"><summary className="w-fit rounded-sm hover:text-text">{say("technologies.parts-that-are-not-explained-here")}</summary><ul className="mt-2 grid gap-1 pl-4">{q.data.unknown.map((u) => <li key={u}><Inline text={u} /></li>)}</ul></details>}
    </div>
  );
}

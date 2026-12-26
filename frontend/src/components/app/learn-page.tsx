"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Check } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, ButtonLink, ErrorState, Skeleton, SkeletonText } from "@/components/ui/basic";
import { CodeBlock, Inline } from "@/components/ui/code";
import { toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { useRepo, useRepoData, useRepoId } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { Block, Lesson, LessonHead, Question } from "@/lib/types";
import { Notes } from "./notes";
import { NoRepo, RepoGone } from "./overview-page";
import { LearnHome } from "@/components/learn/home";
import { Reader } from "@/components/learn/parts";
import { usePlace } from "@/components/learn/place";
import { Story } from "@/components/learn/story";
import { Technologies } from "@/components/learn/technologies";
import { Tours } from "./tours";

export function LearnPage() {
  const id = useRepoId(), repo = useRepo(id), params = useSearchParams(), lessons = useRepoData<LessonHead[]>(id, "lessons"), key = params.get("lesson"), view = params.get("view") ?? "", symbol = Number(params.get("symbol")) || 0, path = params.get("path") ?? "";
  usePlace(id, view === "technologies" ? { title: say("learn-page.what-it-is-made-with"), kind: "technologies", target: {} } : key ? { title: lessons.data?.find((l) => l.key === key)?.title ?? "", kind: "lesson", target: { key } } : null);
  if (!id) return <NoRepo />;
  if (repo.isError) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  const list = lessons.data ?? [], done = list.filter((l) => l.done).length, groups = [...new Set(list.map((l) => l.kind))];
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 gap-12 px-4 pt-10 pb-24 max-md:flex-col sm:px-6 xl:max-w-[94rem] xl:gap-10 2xl:gap-14">
      <nav aria-label={say("learn-page.lessons")} className={cx("w-full shrink-0 md:order-none md:block md:w-56 lg:sticky lg:top-16 lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:overflow-y-auto lg:pb-4", (key || view) ? "max-md:hidden" : "max-md:order-2")}>
        <ul className="mb-6 grid gap-0.5">{([["", say("learn-page.learning-paths")], ["architecture", say("learn-page.how-it-is-built")], ["technologies", say("learn-page.what-it-is-made-with")], ["story", say("learn-page.the-whole-project-in-short")]] as const).map(([v, t]) => { const on = !key && view === v && !symbol && !path; return <li key={v}><Link data-testid={`learn-${v || "home"}`} aria-current={on ? "page" : undefined} href={v === "architecture" ? repoHref("architecture", id, { view: "map", learn: 1 }) : repoHref("learn", id, { view: v || undefined })} className={cx("relative block rounded-md px-2.5 py-1.75 text-[0.8125rem]", on ? "bg-hover font-medium before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-marker" : "text-muted hover:bg-hover hover:text-text")}>{t}</Link></li>; })}</ul>
        <h2 className="px-2.5 text-[0.8125rem] font-semibold">{say("learn-page.lessons")}</h2>
        {lessons.isError ? <ErrorState className="mt-4" error={lessons.error} onRetry={() => void lessons.refetch()} /> : !lessons.data ? <div className="mt-4"><SkeletonText lines={8} /></div> : (
          <>
            <p className="mt-0.5 px-2.5 text-xs text-muted">{rich("learn-page.of-lessons-done", done, list.length)}</p>
            <div className="mx-2.5 mt-2 h-1 overflow-hidden rounded-full bg-hover" role="progressbar" aria-label={say("learn-page.lessons-done")} aria-valuemin={0} aria-valuemax={list.length} aria-valuenow={done}><div className="h-full rounded-full bg-thread transition-[width] duration-500" style={{ width: `${(done / Math.max(1, list.length)) * 100}%` }} /></div>
            {groups.map((g) => (
              <section key={g} className="mt-6"><h2 className="mb-1.5 px-2 text-xs font-medium text-faint">{g === "Module" ? say("learn-page.folder-by-folder") : g}</h2>
                <ol>{list.filter((l) => l.kind === g).map((l) => <li key={l.key}><Link data-testid="lesson-link" data-key={l.key} aria-current={l.key === key ? "page" : undefined} href={repoHref("learn", id, { lesson: l.key })} className={cx("flex items-center gap-2.5 rounded-md px-2.5 py-1.75 text-[0.8125rem] transition-colors", l.key === key ? "bracketed font-medium" : "hover:bg-hover")}><span className={cx("flex size-4 shrink-0 items-center justify-center rounded-full border", l.done ? "border-ok bg-ok text-bg" : "border-line-strong")}>{l.done && <Check className="size-2.5" strokeWidth={3} aria-label={say("learn-page.done")} />}</span><span className="min-w-0 truncate">{l.title}</span><span className="ml-auto shrink-0 text-2xs text-faint">{rich("learn-page.min", l.minutes)}</span></Link></li>)}</ol>
              </section>
            ))}
          </>
        )}
      </nav>
      <div className="w-full min-w-0 flex-1">
        {view && !key && <Link href={repoHref("learn", id)} className="mb-5 inline-block rounded-sm text-[0.8125rem] text-muted hover:text-text md:hidden">{say("learn-page.all-ways-to-learn")}</Link>}
        {key ? <LessonView key={key} repo={id} lesson={key} list={list} /> : view === "technologies" ? <Technologies repo={id} /> : view === "story" ? <div className="max-w-3xl xl:max-w-6xl"><Reader className="mb-7 max-w-96" /><Story key={`${symbol}${path}`} repo={id} of={{ symbol: symbol || undefined, path: symbol ? undefined : path || undefined }} /></div> : (
          <LearnHome repo={id} name={repo.data?.name ?? ""} aside={<>
            <section><h2 className="font-display text-[1.0625rem] font-semibold">{say("learn-page.guided-tours")}</h2><p className="mt-1 mb-3 text-[0.8125rem] text-muted">{say("learn-page.a-walk-over-the-map-one")}</p><Tours repo={id} /></section>
            <section><h2 className="mb-3 font-display text-[1.0625rem] font-semibold">{say("learn-page.your-notes")}</h2><Notes repo={id} /></section>
          </>} />
        )}
      </div>
    </div>
  );
}

function LessonView({ repo, lesson: key, list }: { repo: string; lesson: string; list: LessonHead[] }) {
  const q = useRepoData<Lesson>(repo, `lessons/${key}`), client = useQueryClient(), router = useRouter(), [busy, setBusy] = useState(false), d = q.data;
  const after = list[list.findIndex((l) => l.key === key) + 1];
  if (q.isError) return <><ErrorState title={say("learn-page.this-lesson-is-not-available")} error={q.error} onRetry={() => void q.refetch()} /><ButtonLink className="mt-4" href={repoHref("learn", repo)}>{say("learn-page.all-lessons")}</ButtonLink></>;
  if (!d) return <><Skeleton className="mb-6 h-7 w-1/2" /><SkeletonText lines={9} /></>;
  const finish = async (on: boolean) => {
    setBusy(true);
    try {
      await api.put(`/repositories/${repo}/lessons/${key}`, { done: on });
      client.setQueryData<LessonHead[]>(["repo", repo, "lessons", {}], (l) => l?.map((x) => (x.key === key ? { ...x, done: on } : x)));
      client.setQueryData<Lesson>(["repo", repo, `lessons/${key}`, {}], (l) => l && { ...l, done: on });
      if (on && after) { router.push(repoHref("learn", repo, { lesson: after.key })); window.scrollTo(0, 0); }
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  const at = list.findIndex((l) => l.key === key);
  const places = [...new Map(d.blocks.flatMap((b) => (b.type === "code" ? [{ path: b.path, start: b.start, end: b.end }] : b.type === "steps" ? b.items.map((x) => ({ path: x.path, start: x.start, end: x.end })) : [])).map((x) => [`${x.path}:${x.start}`, x])).values()];
  return (
    <div className="xl:grid xl:grid-cols-[minmax(0,44rem)_18rem] xl:items-start xl:gap-14">
    <article data-testid="lesson" data-key={key} className="max-w-2xl xl:max-w-none">
      <Link href={repoHref("learn", repo)} className="mb-4 inline-block rounded-sm text-[0.8125rem] text-muted hover:text-text md:hidden">{say("learn-page.all-lessons")}</Link>
      <h2 className="font-display text-[2rem] leading-[1.15] font-bold tracking-[-0.02em] break-words">{d.title}</h2>
      <p className="mt-1.5 text-[0.9375rem] text-muted">{d.about}</p>
      <div className="mt-7 grid gap-4">{d.blocks.map((b, i) => <LessonBlock key={i} b={b} repo={repo} />)}</div>
      {d.questions.length > 0 && <section className="mt-10 border-t border-line pt-7"><h3 className="text-base font-semibold">{say("learn-page.check-what-you-know")}</h3><ol className="mt-4 grid gap-8">{d.questions.map((x, i) => <Quiz key={x.id} n={i + 1} q={x} repo={repo} lesson={key} />)}</ol></section>}
      <div className="mt-10 flex flex-wrap items-center gap-2 border-t border-line pt-6">
        {d.done ? <><span className="mr-2 flex items-center gap-1.5 text-muted"><Check className="size-4" />{say("learn-page.done")}</span>{after && <ButtonLink variant="primary" href={repoHref("learn", repo, { lesson: after.key })}>{rich("learn-page.next", after.title)}</ButtonLink>}<Button variant="ghost" busy={busy} onClick={() => void finish(false)}>{say("learn-page.mark-as-not-done")}</Button></>
          : <Button variant="primary" busy={busy} onClick={() => void finish(true)} data-testid="lesson-done">{after ? say("learn-page.mark-as-done-and-go-on") : say("learn-page.mark-as-done")}</Button>}
      </div>
    </article>
    <aside aria-label={say("learn-page.about-this-lesson")} className="sticky top-16 hidden gap-7 border-l border-line pl-6 text-[0.8125rem] xl:grid">
      <div>
        <p className="font-semibold">{rich("learn-page.lesson-of", at + 1, list.length)}</p>
        <p className="mt-0.5 text-muted">{rich("learn-page.about-minutes", list[at]?.minutes ?? 1)}{d.questions.length > 0 && rich("learn-page.and-questions", d.questions.length)}</p>
      </div>
      {after && <div><h3 className="mb-1.5 text-xs text-faint">{say("learn-page.up-next")}</h3><Link href={repoHref("learn", repo, { lesson: after.key })} className="block rounded-lg border border-line bg-panel px-3 py-2.5 font-medium transition-colors hover:border-line-strong">{after.title}</Link></div>}
      {places.length > 0 && <div><h3 className="mb-1.5 text-xs text-faint">{say("learn-page.code-shown-here")}</h3><ul className="grid gap-1">{places.slice(0, 10).map((x) => <li key={`${x.path}:${x.start}`}><Link href={codeHref(repo, x.path, x.start, x.end)} className="block truncate rounded-sm font-mono text-xs text-muted underline decoration-line-strong/50 underline-offset-3 hover:text-text" title={x.path}>{x.path.split("/").at(-1)}{x.start > 1 ? `:${x.start}` : ""}</Link></li>)}</ul></div>}
    </aside>
    </div>
  );
}

function LessonBlock({ b, repo }: { b: Block; repo: string }) {
  if (b.type === "text") return <p className="text-[0.9375rem] leading-relaxed"><Inline text={b.text} /></p>;
  if (b.type === "heading") return <h3 className="mt-4 text-base font-semibold break-words">{b.text}</h3>;
  if (b.type === "list") return <ol className="grid gap-1.5">{b.items.map((t, i) => <li key={i} className="grid grid-cols-[1.5rem_1fr]"><span className="text-faint tabular-nums">{i + 1}</span><span><Inline text={t} /></span></li>)}</ol>;
  if (b.type === "code") return (
    <figure className="min-w-0 overflow-hidden rounded-lg border border-line bg-panel"><figcaption className="flex items-center justify-between gap-2 border-b border-line px-3.5 py-2 text-xs text-muted"><span className="truncate font-mono">{b.path}</span><Link className="flex shrink-0 items-center rounded-sm hover:text-text" href={codeHref(repo, b.path, b.start, b.end)}>{say("learn-page.open")}<ArrowUpRight className="size-3" /></Link></figcaption><CodeBlock code={b.code} language={b.language} start={b.start} /></figure>
  );
  if (b.type === "links") return <ul className="sheet divide-y divide-line">{b.items.map((x, i) => <li key={i}><Link href={codeHref(repo, x.path, x.start > 1 ? x.start : undefined, x.end)} className="block px-4 py-2.5 -outline-offset-2 transition-colors hover:bg-hover/70"><span className="font-mono text-[0.8125rem] break-all">{x.title}</span>{x.text && <span className="block text-[0.8125rem] text-muted"><Inline text={x.text} /></span>}</Link></li>)}</ul>;
  return <ol>{b.items.map((x, i) => <li key={i} className="grid grid-cols-[1.5rem_1fr] gap-2"><span className="flex flex-col items-center"><span className="mt-2 size-2.5 rounded-full border-2 border-thread" />{i < b.items.length - 1 && <span className="w-0.5 flex-1 rounded-full bg-thread/55" />}</span><Link href={codeHref(repo, x.path, x.start, x.end)} className="mb-1 rounded-md px-2 py-1.5 transition-colors hover:bg-hover"><span className="font-medium">{x.title}</span> <span className="text-xs text-faint">{x.stage}</span><span className="block text-[0.8125rem] text-muted"><Inline text={x.text} /></span></Link></li>)}</ol>;
}

function Quiz({ q, n, repo, lesson }: { q: Question; n: number; repo: string; lesson: string }) {
  const [given, setGiven] = useState(q.given), [result, setResult] = useState<{ answer: number; why: string } | null>(q.answer !== undefined ? { answer: q.answer, why: q.why ?? "" } : null), [busy, setBusy] = useState(false), client = useQueryClient();
  const answer = async (choice: number) => {
    setBusy(true);
    try {
      const r = await api.post<{ answer: number; why: string }>(`/repositories/${repo}/lessons/${lesson}/answer`, { question: q.id, choice });
      setGiven(choice);
      setResult(r);
      client.setQueryData<Lesson>(["repo", repo, `lessons/${lesson}`, {}], (l) => l && { ...l, questions: l.questions.map((x) => (x.id === q.id ? { ...x, given: choice, answer: r.answer, why: r.why } : x)) });
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  return (
    <li>
      <p className="font-medium" id={`q-${q.id}`}>{n}. <Inline text={q.prompt} /></p>
      <div role="group" aria-labelledby={`q-${q.id}`} className="mt-2 grid gap-1.5">
        {q.options.map((o, i) => {
          const right = result?.answer === i, wrong = result && given === i && !right;
          return <button key={i} type="button" data-testid="quiz-option" data-question={q.id} disabled={busy || !!result} onClick={() => void answer(i)} className={cx("flex items-center justify-between gap-3 rounded-lg border px-4 py-2.75 text-left break-all transition-[background-color,border-color]", right ? "border-ok bg-ok/8" : wrong ? "border-danger bg-danger-wash" : "border-line-strong/45 enabled:bg-raised enabled:shadow-key enabled:hover:border-line-strong enabled:hover:bg-hover", result && !right && !wrong && "text-faint")}><Inline text={o} />{right ? <span className="shrink-0 text-xs text-ok">{given === i ? say("learn-page.your-answer-correct") : say("learn-page.correct-answer")}</span> : wrong && <span className="shrink-0 text-xs text-danger">{say("learn-page.your-answer")}</span>}</button>;
        })}
      </div>
      {result && <p role="status" data-testid="quiz-result" data-correct={result.answer === given} className="mt-2 text-[0.8125rem] text-muted"><Inline text={result.why} /></p>}
    </li>
  );
}

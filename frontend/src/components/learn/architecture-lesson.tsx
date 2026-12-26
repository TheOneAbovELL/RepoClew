"use client";
import { rich, say } from "@/lib/say";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Button, ButtonLink, ErrorState, IconButton, SkeletonText, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { cx } from "@/lib/cx";
import { repoHref } from "@/lib/links";
import type { ArchitectureLesson, Chapter } from "@/lib/types";
import { Points, Reader, Source } from "./parts";

/** The end of a long path. The whole of it is in the title and in the source below. */
const shortName = (s: string) => (/^[\w.@-]+(\/[\w.@-]+){3,}$/.test(s) ? s.split("/").slice(-2).join("/") : s);

/** A lesson beside the map. The map shows what the chapter speaks about, and choosing a part there finds it here. */
export function LessonPanel({ after, lesson, error, retry, at, go, close, chosen, look, named }: {
  /** Where "Finish" leads. */ after: string; lesson?: ArchitectureLesson; error: unknown; retry: () => void; at: number; go: (chapter: number) => void; close: () => void; /** The box chosen on the map. */ chosen: string | null; /** Shows some boxes on the map, and the way between them. */ look: (keys: string[] | null) => void; /** The name of a box, where its key is not one to read. */ named?: (key: string) => string | undefined;
}) {
  const c = lesson?.chapters[at], head = useRef<HTMLHeadingElement>(null), moved = useRef(false), last = !!lesson && at >= lesson.chapters.length - 1, box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (moved.current) head.current?.focus({ preventScroll: true }); moved.current = true; box.current?.scrollTo(0, 0); }, [at]);
  return (
    <aside data-testid="architecture-lesson" aria-label={say("architecture-lesson.architecture-lesson")} className="flex shrink-0 flex-col overflow-hidden border border-line bg-panel max-lg:h-[56%] md:rounded-xl lg:w-[27rem]">
      <div className="shrink-0 border-b border-line px-5 pt-3.5 pb-3">
        <div className="flex items-start gap-3"><div className="min-w-0 flex-1"><p className="truncate text-[0.8125rem] font-medium">{lesson?.title ?? say("architecture-lesson.how-this-system-is-built")}</p>
          {lesson && <ol aria-label={say("architecture-lesson.chapters")} className="mt-1.5 flex gap-1">{lesson.chapters.map((x, i) => <li key={x.key} className="min-w-0 flex-1"><button type="button" aria-label={say("architecture-lesson.chapter", i + 1, x.title)} aria-current={i === at ? "step" : undefined} title={x.title} onClick={() => go(i)} className="group block w-full py-1.5"><span className={cx("block h-1 rounded-full transition-colors", i === at ? "bg-marker" : i < at ? "bg-accent" : "bg-line-strong/45 group-hover:bg-line-strong")} /></button></li>)}</ol>}</div>
          <IconButton label={say("architecture-lesson.end-the-lesson")} className="-mr-1.5" onClick={close}><X className="size-4" /></IconButton></div>
        <Reader className="mt-2 max-sm:[&>p]:hidden" />
      </div>
      <div ref={box} className="min-h-0 flex-1 overflow-y-auto px-5 py-5 text-[0.875rem]">
        {error ? <ErrorState title={say("architecture-lesson.this-lesson-is-not-available")} error={error} onRetry={retry} /> : !c ? <SkeletonText lines={9} /> : <Body key={c.key} c={c} head={head} n={at + 1} of={lesson!.chapters.length} chosen={chosen} look={look} named={named} />}
      </div>
      {lesson && <div className="flex shrink-0 items-center justify-between gap-2 border-t border-line px-5 py-3">
        <Button size="sm" variant="ghost" disabled={at === 0} onClick={() => go(at - 1)}><ArrowLeft className="size-3.5" />{say("architecture-lesson.back")}</Button>
        {last ? <ButtonLink size="sm" variant="primary" href={after}>{say("architecture-lesson.finish")}</ButtonLink> : <Button size="sm" variant="primary" data-testid="chapter-next" onClick={() => go(at + 1)}><span className="max-w-56 truncate">{rich("architecture-lesson.next", lesson.chapters[at + 1]!.title)}</span><ArrowRight className="size-3.5 shrink-0" /></Button>}
      </div>}
    </aside>
  );
}

function Body({ c, head, n, of, chosen, look, named }: { c: Chapter; head: React.RefObject<HTMLHeadingElement | null>; n: number; of: number; chosen: string | null; look: (keys: string[] | null) => void; named?: (key: string) => string | undefined }) {
  const [on, setOn] = useState<number | null>(null), name = (k: string) => c.components.find((x) => x.key === k)?.name ?? named?.(k) ?? (k.split("/").at(-1) || k).replace(/^\w+:/, ""), row = useRef<HTMLLIElement>(null);
  useEffect(() => { if (chosen) row.current?.scrollIntoView({ block: "nearest" }); }, [chosen]);
  return (
    <>
      <p className="text-xs text-faint tabular-nums">{rich("architecture-lesson.chapter-of-about-min", n, of, c.minutes)}</p>
      <h2 ref={head} tabIndex={-1} data-testid="chapter-title" className="mt-0.5 font-display text-[1.375rem] leading-snug font-bold tracking-[-0.01em] outline-none">{c.title}</h2>
      {c.question && <p className="mt-1 text-muted">{c.question}</p>}
      <Points items={c.points} className="mt-5" />
      {c.components.length > 0 && <section className="mt-6 border-t border-line pt-4"><h3 className="mb-1.5 font-semibold">{say("architecture-lesson.the-parts")}</h3>
        <ul>{c.components.map((x) => { const here = chosen === x.key; return <li key={x.key} ref={here ? row : undefined} className={cx("-mx-2 rounded-md px-2 py-2", here && "bg-marker-wash")}><button type="button" data-testid="lesson-part" onClick={() => look([x.key])} className="rounded-sm text-left font-medium hover:underline" title={x.name}>{shortName(x.name)}</button><p className="text-muted"><Inline text={x.job} /></p>{here && x.why && <p className="mt-1"><Inline text={x.why} /></p>}{x.repository ? <Link href={repoHref("repo", x.repository)} className="text-xs text-faint underline underline-offset-3 hover:text-text">{say("architecture-lesson.open-it")}</Link> : <Source path={x.path} line={x.line} />}</li>; })}</ul></section>}
      {c.journey.length > 0 && <section className="mt-6 border-t border-line pt-4"><h3 className="font-semibold">{say("architecture-lesson.what-travels-between-them")}</h3><p className="mb-2 text-[0.8125rem] text-muted">{say("architecture-lesson.choose-a-connection-to-see-it")}</p>
        <ol>{c.journey.map((j, i) => <li key={i} className={cx("-mx-2 rounded-md px-2 py-2", on === i && "bg-marker-wash")}><button type="button" data-testid="lesson-link" aria-pressed={on === i} onClick={() => { setOn(on === i ? null : i); look(on === i ? null : [j.from, j.to]); }} className="flex w-full items-center gap-2 rounded-sm text-left font-medium"><span className="truncate">{name(j.from)}</span><ArrowRight aria-label={say("architecture-lesson.to")} className="size-3.5 shrink-0 text-accent" /><span className="truncate">{name(j.to)}</span></button><p><Inline text={j.carries} /></p>{(on === i || !j.carries) && j.why && <p className="text-muted"><Inline text={j.why} /></p>}<span className="flex items-center gap-3"><Source path={j.path} line={j.line} repo={j.repository} />{j.certainty === "inferred" && <Sure certainty="inferred" />}</span></li>)}</ol></section>}
      {c.check && <Check c={c.check} />}
    </>
  );
}

function Check({ c }: { c: NonNullable<Chapter["check"]> }) {
  const [said, setSaid] = useState<number | null>(null);
  return (
    <section data-testid="lesson-check" className="mt-6 border-t border-line pt-4"><h3 className="font-semibold">{say("architecture-lesson.check-yourself")}</h3><p className="mt-1">{c.question}</p>
      <div className="mt-2.5 grid gap-1.5">{c.options.map((o, i) => { const right = said !== null && i === c.answer, wrong = said === i && i !== c.answer; return <button key={i} type="button" data-testid="lesson-option" disabled={said !== null} onClick={() => setSaid(i)} className={cx("rounded-md border px-3 py-2 text-left break-words", right ? "border-ok bg-accent-wash" : wrong ? "border-danger bg-danger-wash" : "border-line bg-bg enabled:hover:border-line-strong")}><Inline text={o} />{right && <span className="ml-2 text-xs text-ok">{say("architecture-lesson.right")}</span>}{wrong && <span className="ml-2 text-xs text-danger">{say("architecture-lesson.not-this-one")}</span>}</button>; })}</div>
      {said !== null && <div role="status" className="mt-3"><p><Inline text={c.because} /></p><Source path={c.path} line={c.line} repo={c.repository} /></div>}
    </section>
  );
}

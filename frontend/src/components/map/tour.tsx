"use client";
import { rich, say } from "@/lib/say";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button, ButtonLink, ErrorState, IconButton, SkeletonText, Sure } from "@/components/ui/basic";
import { CodeBlock, Inline } from "@/components/ui/code";
import { cx } from "@/lib/cx";
import { useFile } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { Tour } from "@/lib/types";

const SHOWN = 14;

/** One stop at a time, beside the map. The map shows where the stop is, this shows what is there. */
export function TourPanel({ repo, tour, error, retry, at, go, close }: { repo: string; tour?: Tour; error: unknown; retry: () => void; at: number; go: (stop: number) => void; close: () => void }) {
  const stop = tour?.stops[at], file = useFile(repo, stop?.path ?? ""), head = useRef<HTMLHeadingElement>(null), moved = useRef(false), last = !!tour && at >= tour.stops.length - 1;
  useEffect(() => { if (moved.current) head.current?.focus(); moved.current = true; }, [at]);
  const code = stop && file.data ? file.data.content.split("\n").slice(stop.line - 1, Math.min(stop.end, stop.line + SHOWN - 1)).join("\n") : "", more = stop ? stop.end - stop.line + 1 - SHOWN : 0;
  return (
    <aside data-testid="tour" aria-label={say("tour.guided-tour")} className="flex shrink-0 flex-col overflow-hidden border border-line bg-panel shadow-sheet max-lg:h-[52%] md:rounded-xl lg:w-[25rem]">
      <div className="flex shrink-0 items-start gap-3 border-b border-line px-5 pt-4 pb-3">
        <div className="min-w-0 flex-1"><p className="truncate text-xs text-muted">{tour?.title ?? say("tour.guided-tour")}</p>
          {tour && <ol className="mt-2.5 flex gap-1" aria-label={say("tour.stops")}>{tour.stops.map((s, i) => <li key={i} className="min-w-0 flex-1"><button type="button" aria-label={say("tour.stop", i + 1, s.title)} aria-current={i === at ? "step" : undefined} title={s.title} onClick={() => go(i)} className="group block w-full py-1.5"><span className={cx("block h-1 rounded-full transition-colors", i === at ? "bg-marker" : i < at ? "bg-accent" : "bg-line-strong/45 group-hover:bg-line-strong")} /></button></li>)}</ol>}
        </div>
        <IconButton label={say("tour.end-the-tour")} className="-mr-1.5" onClick={close}><X className="size-4" /></IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4" key={at}>
        {error ? <ErrorState title={say("tour.this-tour-is-not-available")} error={error} onRetry={retry} /> : !stop ? <SkeletonText lines={7} /> : <>
          <p className="text-xs text-faint tabular-nums">{rich("tour.stop-of", at + 1, tour!.stops.length)}</p>
          <h2 ref={head} tabIndex={-1} data-testid="tour-title" className="mt-0.5 text-lg leading-snug font-semibold tracking-[-0.015em] outline-none">{stop.title}</h2>
          {stop.text && <p className="mt-2 text-[0.875rem] leading-relaxed whitespace-pre-wrap"><Inline text={stop.text} /></p>}
          {!stop.path ? stop.why && <p className="mt-3 border-l-2 border-line-strong pl-3 text-[0.8125rem] text-muted">{stop.why}</p> : <>
            <figure className="mt-4 overflow-hidden rounded-lg border border-line bg-bg">
              <figcaption className="flex items-center justify-between gap-3 border-b border-line px-3 py-2 text-2xs text-muted"><span className="truncate font-mono" title={stop.path}>{stop.path}</span><span className="shrink-0">{rich("tour.line", stop.line)}</span></figcaption>
              {file.isError ? <p className="p-3 text-xs text-muted">{say("tour.the-code-could-not-be-loaded")}</p> : !file.data ? <div className="p-3"><SkeletonText lines={4} /></div> : <CodeBlock code={code} language={file.data.language} start={stop.line} className="max-h-72 overflow-auto text-xs" />}
              {more > 0 && <p className="border-t border-line px-3 py-1.5 text-2xs text-faint">{rich("tour.more", more, more === 1 ? say("tour.line-2") : say("tour.lines"))}</p>}
            </figure>
            {stop.why && <p className="mt-2.5 text-xs text-muted">{stop.why}{stop.certainty === "inferred" && <> <Sure certainty="inferred" /></>}</p>}
            <ButtonLink size="sm" className="mt-3" href={codeHref(repo, stop.path, stop.line, stop.end)}>{say("tour.open-it-in-the-code")}</ButtonLink>
          </>}
          {stop.question && <div className="mt-5 rounded-lg bg-accent-wash px-3.5 py-3"><p className="text-xs font-medium text-accent">{say("tour.look-for-it")}</p><p className="mt-0.5 text-[0.8125rem]">{stop.question}</p></div>}
        </>}
      </div>
      {tour && <div className="flex shrink-0 items-center justify-between gap-2 border-t border-line px-5 py-3">
        <Button size="sm" variant="ghost" disabled={at === 0} onClick={() => go(at - 1)}><ArrowLeft className="size-3.5" />{say("tour.back")}</Button>
        {last ? <ButtonLink size="sm" variant="primary" href={repoHref("learn", repo)}>{say("tour.finish")}</ButtonLink> : <Button size="sm" variant="primary" data-testid="tour-next" onClick={() => go(at + 1)}>{rich("tour.next", <span className="max-w-44 truncate">{tour.stops[at + 1]!.title}</span>)}<ArrowRight className="size-3.5 shrink-0" /></Button>}
      </div>}
    </aside>
  );
}

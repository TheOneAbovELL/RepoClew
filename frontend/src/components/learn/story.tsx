"use client";
import { say } from "@/lib/say";
import { Bookmark, CircleHelp, PenLine } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorState, SkeletonText, Sure, textareaClass } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { toast, toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { usePrefs, useRepoData, useRole } from "@/lib/hooks";
import { hueVar } from "@/lib/hues";
import { codeHref, repoHref } from "@/lib/links";
import type { Reason, Story as StoryData, StoryQuestion } from "@/lib/types";
import { openCode } from "@/lib/workspace";
import { Points, Source, Terms } from "./parts";

export interface Subject { symbol?: number; path?: string }
const STAGE: Record<string, [string, Parameters<typeof hueVar>[0]]> = { trigger: ["Begins", "violet"], check: ["Checked", "orange"], handler: ["Received", "blue"], work: [say("story.worked-out"), "blue"], data: [say("story.stored-data"), "green"], outside: ["Outside", "slate"], answer: ["Answered", "teal"], error: [say("story.goes-wrong"), "rose"] };

/** What, why, how, where and what if: the same order for every subject, so that a reader knows where to look. */
export function Story({ repo, of, ask, dense }: { repo: string; of: Subject; /** Puts a question to the assistant in place. Without it the question opens the workspace. */ ask?: (q: string) => void; /** Beside the code, where the heading is already there. */ dense?: boolean }) {
  const role = useRole(repo), writes = role === "owner" || role === "editor";
  const level = usePrefs((s) => s.level), router = useRouter(), client = useQueryClient();
  const q = useRepoData<StoryData>(repo, "story", { level, ...(of.symbol ? { symbol_id: of.symbol } : of.path ? { path: of.path } : {}) }, { keep: true }), d = q.data;
  if (q.isError) return <ErrorState className={dense ? "m-4" : ""} error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className={dense ? "p-5" : ""}><SkeletonText lines={9} /></div>;
  const s = d.subject, open = (x: StoryQuestion) => {
    if (x.kind === "ask") return ask ? ask(x.text) : router.push(`${codeHref(repo, s.path || x.path || "README.md", s.start > 1 ? s.start : undefined)}&ask=${encodeURIComponent(x.text)}`);
    if (x.kind === "flow") return router.push(repoHref("architecture", repo, { view: "flow", symbol: x.symbol_id ?? s.symbol?.id ?? undefined }));
    if (x.kind === "change") return router.push(repoHref("architecture", repo, { view: "impact", symbol: x.symbol_id ?? s.symbol?.id ?? undefined, path: x.symbol_id || s.symbol?.id ? undefined : x.path || s.path }));
    if (x.kind === "callers") return router.push(repoHref("architecture", repo, { view: "calls", symbol: x.symbol_id ?? s.symbol?.id ?? undefined }));
    if (x.kind === "values") return router.push(codeHref(repo, s.path, s.start, s.end));
    return router.push(repoHref("learn", repo, { view: "story", symbol: x.symbol_id ?? undefined, path: x.symbol_id ? undefined : x.path }));
  };
  const keep = async () => { try { await api.post(`/repositories/${repo}/learning/bookmarks`, { title: s.title, path: s.path, line: s.start, end: s.end }); await client.invalidateQueries({ queryKey: ["repo", repo, "learning"] }); await client.invalidateQueries({ queryKey: ["repo", repo, "notes"] }); toast(say("story.saved-to-your-notes"), "success"); } catch (e) { toastError(e); } };
  const pad = dense ? "px-5" : "";
  const terms = d.terms.length > 0 && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-3 font-semibold">{say("story.words-used-here")}</h3><Terms items={d.terms} /></section>;
  const questions = d.questions.length > 0 && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-2 font-semibold">{say("story.ask-next")}</h3><ul>{d.questions.map((x) => <li key={x.text}><button type="button" data-testid="story-question" onClick={() => open(x)} className="-mx-2 flex w-[calc(100%+1rem)] items-start gap-2.5 rounded-md px-2 py-1.75 text-left hover:bg-hover"><CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />{x.text}</button></li>)}</ul></section>;
  const next = d.next.length > 0 && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-2 font-semibold">{say("story.read-next")}</h3><ul>{d.next.map((n, i) => <li key={i}><button type="button" onClick={() => (n.symbol?.id ? router.push(repoHref("learn", repo, { view: "story", symbol: n.symbol.id })) : openCode(n.path, 1))} className="-mx-2 block w-[calc(100%+1rem)] rounded-md px-2 py-1.75 text-left hover:bg-hover"><span className="font-medium">{n.title}</span><span className="block text-[0.8125rem] text-muted">{n.why}</span></button></li>)}</ul></section>;
  const unknown = d.unknown.length > 0 && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-2 font-semibold">{say("story.what-the-source-does-not-say")}</h3><ul className="grid gap-1.5 border-l border-dashed border-line-strong pl-3 text-[0.8125rem] text-muted">{d.unknown.map((u, i) => <li key={i}><Inline text={u} /></li>)}</ul></section>;
  const told = (
    <>
      <header className={cx(pad, dense ? "pt-5 pb-5" : "pb-7")}>
        <div className="flex items-start justify-between gap-4"><h2 className={cx("break-words", dense ? "text-lg font-semibold tracking-[-0.012em]" : "font-display text-[2rem] leading-[1.15] font-bold tracking-[-0.02em]")}>{s.title}</h2>{s.path && <Button size="sm" variant="ghost" className="shrink-0" onClick={() => void keep()} data-testid="story-bookmark"><Bookmark className="size-3.5" />{say("story.keep")}</Button>}</div>
        <p data-testid="story-short" className={cx("mt-2 leading-[1.65]", dense ? "text-[0.9375rem]" : "max-w-prose text-[1.0625rem]")}><Inline text={d.short} /></p>
        {!dense && s.path && <Source path={s.path} line={s.start} className="mt-2" />}
      </header>
      {(["what", "why"] as const).flatMap((k) => d.sections.filter((x) => x.key === k)).map((x) => <section key={x.key} data-testid={`story-${x.key}`} className={cx("border-t border-line py-5", pad)}><h3 className="mb-3 font-semibold">{x.title}</h3><Points items={x.points} className={dense ? "" : "max-w-prose"} />{x.key === "why" && writes && <Because key={`${of.symbol}${of.path}`} repo={repo} of={of} reason={d.reason} />}</section>)}
      {!d.sections.some((x) => x.key === "why") && writes && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-3 font-semibold">{say("story.why-it-exists")}</h3><Because repo={repo} of={of} reason={d.reason} /></section>}
      {d.steps.length > 1 && <section className={cx("border-t border-line py-5", pad)}><h3 className="mb-3 font-semibold">{say("story.the-way-through")}</h3><Thread steps={d.steps} /></section>}
      {d.sections.filter((x) => x.key !== "what" && x.key !== "why").map((x) => <section key={x.key} data-testid={`story-${x.key}`} className={cx("border-t border-line py-5", pad)}><h3 className="mb-3 font-semibold">{x.title}</h3><Points items={x.points} className={dense ? "" : "max-w-prose"} /></section>)}
    </>
  );
  return (
    <div data-testid="story" data-level={d.level} aria-busy={q.isPlaceholderData} className={cx("text-[0.875rem] transition-opacity", !dense && "xl:grid xl:grid-cols-[minmax(0,1fr)_20rem] xl:items-start xl:gap-12", q.isPlaceholderData && "opacity-60")}>
      {dense ? <>{told}{terms}{questions}{next}{unknown}</> : <><div className="min-w-0">{told}{unknown}</div><div className="xl:border-l xl:border-line xl:pl-8 xl:[&>section:first-child]:border-t-0 xl:[&>section:first-child]:pt-0">{terms}{questions}{next}</div></>}
    </div>
  );
}

/** What no analysis can know: why somebody did it this way. Written by a person and shown with their name. */
function Because({ repo, of, reason }: { repo: string; of: Subject; reason: Reason | null }) {
  const [text, setText] = useState<string | null>(null), [busy, setBusy] = useState(false), client = useQueryClient();
  const run = async (f: () => Promise<unknown>) => { setBusy(true); try { await f(); await client.invalidateQueries({ queryKey: ["repo", repo, "story"] }); setText(null); } catch (e) { toastError(e); } finally { setBusy(false); } };
  if (text === null) return <Button size="sm" className="mt-4" data-testid="reason-write" onClick={() => setText(reason?.text ?? "")}><PenLine className="size-3.5" />{reason ? say("story.change-what-was-written") : say("story.write-down-the-reason")}</Button>;
  return (
    <form className="mt-4 grid gap-2" onSubmit={(e) => { e.preventDefault(); void run(() => api.put(`/repositories/${repo}/reasons`, { ...(of.symbol ? { symbol_id: of.symbol } : { path: of.path ?? "" }), text: text.trim() })); }}>
      <label htmlFor="reason-text" className="text-[0.8125rem] text-muted">{say("story.why-is-it-done-this-way")}</label>
      <textarea id="reason-text" data-testid="reason-text" autoFocus rows={4} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} className={textareaClass} />
      <div className="flex gap-2"><Button size="sm" type="submit" variant="primary" busy={busy} disabled={text.trim().length < 3} data-testid="reason-save">{say("story.save")}</Button><Button size="sm" variant="ghost" onClick={() => setText(null)}>{say("story.cancel")}</Button>{reason && <Button size="sm" variant="ghost" className="ml-auto" disabled={busy} onClick={() => void run(() => api.del(`/repositories/${repo}/reasons/${reason.id}`))}>{say("story.delete")}</Button>}</div>
    </form>
  );
}

/** One thread from what sets it off to the answer. Dashed where the source does not prove the next step. */
export function Thread({ steps }: { steps: StoryData["steps"] }) {
  return (
    <ol data-testid="story-thread">
      {steps.map((s, i) => {
        const [word, hue] = STAGE[s.stage] ?? ["", "slate"], last = i === steps.length - 1, sure = steps[i + 1]?.certainty !== "inferred";
        return (
          <li key={i} className="relative grid grid-cols-[1.25rem_1fr] gap-x-3 pb-4 last:pb-0">
            {!last && <span aria-hidden className={cx("absolute top-4 bottom-0 left-[0.5625rem] border-l-2", !sure && "border-dashed")} style={{ borderColor: hueVar(STAGE[steps[i + 1]!.stage]?.[1] ?? "slate") }} />}
            <span aria-hidden className="mt-1 ml-0.75 size-3.5 rounded-full border-[3px] bg-bg" style={{ borderColor: hueVar(hue) }} />
            <div className="min-w-0"><p className="flex flex-wrap items-baseline gap-x-2"><button type="button" onClick={() => openCode(s.path, s.line)} className="rounded-sm text-left font-medium break-words hover:underline">{s.title}</button><span className="text-xs text-faint">{word}</span>{s.certainty === "inferred" && <Sure certainty="inferred" />}</p>{s.text && <p className="text-[0.8125rem] text-muted"><Inline text={s.text} /></p>}<Source path={s.path} line={s.line} /></div>
          </li>
        );
      })}
    </ol>
  );
}

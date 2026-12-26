"use client";
import { rich, say } from "@/lib/say";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Check, History, Plus, Square, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Notes } from "@/components/app/notes";
import { Button, Empty, ErrorState, IconButton, SkeletonText } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { Markdown } from "@/components/ui/markdown";
import { toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { questions } from "@/lib/discover";
import { ago } from "@/lib/format";
import { useAi, useRepoData } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { lineLabel, type Selection } from "@/lib/selection";
import { baseName, folderOf } from "@/lib/tree";
import type { AskPlan, Catalogue, ChatMessage, Conversation, Explanation, LessonHead, RepoFull } from "@/lib/types";
import { ask, newChat, openChat, openCode, useChat } from "@/lib/workspace";
import { Block, Cite, Engine, Name } from "./shared";

export function LearnPanel({ repo, selection, explanation }: { repo: string; selection: Selection | null; explanation: Explanation | undefined }) {
  const lessons = useRepoData<LessonHead[]>(repo, "lessons"), list = lessons.data ?? [], folder = selection ? folderOf(selection.path) : "";
  const about = list.filter((l) => l.kind === "Module" && (l.title === folder || folder.startsWith(`${l.title}/`) || (!folder && l.title === "(top level)"))).sort((a, b) => b.title.length - a.title.length)[0];
  const done = list.filter((l) => l.done).length, next = list.find((l) => !l.done);
  const link = (l: LessonHead) => <Link href={repoHref("learn", repo, { lesson: l.key })} className="-mx-1.5 flex items-start gap-2 rounded-md px-1.5 py-1.5 hover:bg-hover"><span className={cx("mt-1 flex size-3.5 shrink-0 items-center justify-center rounded-full border", l.done ? "border-text bg-text text-bg" : "border-line-strong")}>{l.done && <Check className="size-2.5" strokeWidth={3} />}</span><span><span className="text-[0.8125rem] font-medium">{l.title}</span><span className="block text-xs text-muted">{rich("learn-ask.min", l.about.replace(/\.$/, ""), l.minutes)}</span></span></Link>;
  return (
    <div>
      {explanation && explanation.concepts.length > 0 && <Block title={say("learn-ask.ideas-in-what-you-selected")}><dl className="grid gap-2">{explanation.concepts.map((c) => <div key={c.name}><dt className="text-[0.8125rem] font-medium">{c.name}</dt><dd className="text-[0.8125rem] text-muted">{c.text}</dd></div>)}</dl></Block>}
      <Block title={say("learn-ask.lessons-from-this-repository")} aside={list.length > 0 && <span className="text-2xs text-faint">{rich("learn-ask.of-done", done, list.length)}</span>}>
        {lessons.isError ? <ErrorState error={lessons.error} onRetry={() => void lessons.refetch()} /> : !lessons.data ? <SkeletonText /> : <>{about && <><p className="mb-1 text-xs text-faint">{say("learn-ask.about-this-folder")}</p>{link(about)}</>}{next && next !== about && <><p className="mt-2 mb-1 text-xs text-faint">{say("learn-ask.next-in-your-path")}</p>{link(next)}</>}<Link href={repoHref("learn", repo)} className="mt-2 inline-block rounded-sm text-xs text-muted underline underline-offset-3 hover:text-text">{say("learn-ask.all-lessons")}</Link></>}
      </Block>
      {selection && <Block title={say("learn-ask.notes-on", baseName(selection.path))}><Notes repo={repo} path={selection.path} at={{ path: selection.path, start: selection.start, end: selection.whole ? selection.start : selection.end }} /></Block>}
    </div>
  );
}

export function AskPanel({ repo, selection, subject }: { repo: RepoFull; selection: Selection | null; /** The function or type around the selection. */ subject?: string }) {
  const { id, messages, live } = useChat(), engine = useAi(), client = useQueryClient(), [removing, setRemoving] = useState<string | number>("");
  const [text, setText] = useState(""), [past, setPast] = useState(false), [attach, setAttach] = useState(true);
  const list = useRef<HTMLDivElement>(null);
  const picked = selection && !selection.whole ? selection : null, ai = repo.ai_enabled && engine.configured;
  const history = useQuery({ queryKey: ["repo", repo.id, "conversations"], queryFn: () => api.get<Conversation[]>(`/repositories/${repo.id}/conversations`), enabled: past, staleTime: 0 });
  // An answer is read from its beginning, so the latest question goes to the top and stays there.
  useEffect(() => {
    [...(list.current?.querySelectorAll('[data-role="user"]') ?? [])].at(-1)?.scrollIntoView({ block: "start" });
  }, [messages.length, id]);

  const send = (q: string) => {
    if (q.trim().length < 2 || live) return;
    setText("");
    setPast(false);
    void ask(q.trim(), attach ? selection : null);
  };
  const starts = useRepoData<Catalogue>(repo.id, "catalogue", { limit: 8 }, { enabled: !messages.length && !subject });
  const starters = questions(repo.overview, starts.data?.flows ?? [], picked ? subject : undefined);
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-10 shrink-0 items-center gap-1 border-b border-line px-5">
        <p className="min-w-0 flex-1 truncate text-xs text-muted">{ai ? say("learn-ask.answers-from-code-it-is-shown", engine.label) : say("learn-ask.answered-from-the-index-of-this")}</p>
        <IconButton label={say("learn-ask.earlier-conversations")} active={past} data-testid="ask-history" onClick={() => setPast((p) => !p)}><History className="size-3.5" /></IconButton>
        <IconButton label={say("learn-ask.new-conversation")} data-testid="ask-new" disabled={!messages.length && !live && !past} onClick={() => { newChat(); setPast(false); }}><Plus className="size-4" /></IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {past ? (
          <div className="p-2">
            {history.isError ? <ErrorState error={history.error} onRetry={() => void history.refetch()} /> : !history.data ? <div className="p-2"><SkeletonText /></div> : !history.data.length ? <p className="p-2 text-[0.8125rem] text-muted">{say("learn-ask.conversations-about-this-repository-are-kept")}</p> : history.data.map((c) => (
              <div key={c.id} className="flex items-center gap-1"><button type="button" aria-current={c.id === id || undefined} onClick={() => void openChat(c.id).then(() => setPast(false), toastError)} className="min-w-0 flex-1 rounded-md px-2 py-1.5 text-left hover:bg-hover"><span className="block truncate text-[0.8125rem]">{c.title}</span><span className="text-2xs text-faint">{ago(c.updated_at)}</span></button>
                <IconButton label={say("learn-ask.delete-conversation")} disabled={removing === c.id} onClick={() => { setRemoving(c.id); void api.del(`/repositories/${repo.id}/conversations/${c.id}`).then(() => { if (c.id === id) newChat(); return client.invalidateQueries({ queryKey: ["repo", repo.id, "conversations"] }); }).catch(toastError).finally(() => setRemoving("")); }}><Trash2 className="size-3.5" /></IconButton></div>
            ))}
          </div>
        ) : messages.length === 0 ? (
          <Empty className="px-5" title={picked && subject ? say("learn-ask.ask-about", subject) : picked ? say("learn-ask.ask-about-the-selection") : say("learn-ask.ask-about-this-repository")}>{rich("learn-ask.answers-point-to-the-lines-they", ai ? "" : say("learn-ask.without-an-ai-provider-the-assistant"))}
            <div className="mt-4 grid justify-items-start gap-1.5">{starters.map((s) => <button key={s} type="button" onClick={() => send(s)} className="rounded-md border border-line px-2.5 py-1.5 text-left text-text hover:border-line-strong">{s}</button>)}</div>
          </Empty>
        ) : (
          <div ref={list} className="grid gap-5 px-5 py-4" aria-live="polite">
            {messages.map((m) => <Message key={m.id} m={m} />)}
            {live && (live.text ? <Message m={{ id: 0, role: "assistant", content: live.text, citations: live.citations, engine: live.engine }} streaming /> : <p role="status" className="animate-pulse-soft text-[0.8125rem] text-muted">{say("learn-ask.reading-the-relevant-code")}</p>)}
          </div>
        )}
      </div>
      <form className="shrink-0 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <div className="rounded-md border border-line-strong/60 bg-bg focus-within:border-marker-text">
          {picked && <label className="flex items-center gap-2 border-b border-line px-3 py-1.5 text-xs text-muted"><input type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} className="accent-(--primary)" /><span className="truncate">{rich("learn-ask.about", baseName(picked.path), lineLabel(picked.start, picked.end).toLowerCase())}</span></label>}
          <textarea data-testid="ask-input" aria-label={say("learn-ask.your-question")} rows={2} maxLength={4000} value={text} placeholder={say("learn-ask.ask-a-question")} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text); } }} className="block w-full resize-none bg-transparent px-3 pt-2 text-sm outline-none placeholder:text-faint" />
          <div className="flex items-center justify-between px-2 pb-2"><span className="px-1 text-2xs text-faint">{say("learn-ask.enter-sends-shift-enter-adds-a")}</span>
            {live ? <Button size="sm" onClick={() => live.stop.abort()} data-testid="ask-stop"><Square className="size-3 fill-current" />{say("learn-ask.stop")}</Button> : <Button size="sm" type="submit" variant="primary" className="w-7 px-0" aria-label={say("learn-ask.send")} disabled={text.trim().length < 2} data-testid="ask-send"><ArrowUp className="size-4" /></Button>}</div>
        </div>
      </form>
    </div>
  );
}

function Message({ m, streaming }: { m: ChatMessage; streaming?: boolean }) {
  if (m.role === "user") return <div data-testid="ask-message" data-role="user" className="scroll-mt-4 border-l-2 border-line-strong pl-3 font-medium break-words whitespace-pre-wrap">{m.content}</div>;
  return (
    <div data-testid="ask-message" data-role="assistant">
      {m.content && <Markdown small text={m.content} citations={m.citations} onOpen={openCode} />}
      {!streaming && m.citations.length > 0 && <details className="mt-3"><summary className="w-fit rounded-sm text-xs text-muted hover:text-text">{m.citations.length === 1 ? say("learn-ask.1-source") : say("learn-ask.sources", m.citations.length)}</summary><div className="mt-2 flex flex-wrap gap-1">{m.citations.map((c) => <Cite key={c.id} c={c} />)}</div></details>}
      {m.plan && <PlanOf plan={m.plan} />}
      {m.notice && <p className="mt-2 text-xs text-muted">{m.notice}</p>}
      {!streaming && m.engine && <div className="mt-2"><Engine name={m.engine} /></div>}
    </div>
  );
}

/** How the answer was reached. Folded, because most readers only want the answer. */
function PlanOf({ plan: p }: { plan: AskPlan }) {
  if (!p.steps.length && !p.missing.length && !p.about.length) return null;
  return (
    <details data-testid="ask-plan" className="mt-2 text-xs text-muted">
      <summary className="w-fit rounded-sm hover:text-text">{say("learn-ask.how-this-was-worked-out")}</summary>
      <div className="mt-2 grid gap-2 border-l border-line pl-3">
        {p.about.length > 0 && <p>{rich("learn-ask.understood-as-a-question-about", p.about.slice(0, 6).map((s, i) => <span key={i}>{i > 0 && ", "}<Name symbol={s} /></span>))}</p>}
        {p.steps.length > 0 && <ol className="grid gap-1">{p.steps.map((s, i) => <li key={i} className="grid grid-cols-[1.25rem_1fr]"><span className="text-faint tabular-nums">{i + 1}</span><span><Inline text={s} /></span></li>)}</ol>}
        {p.missing.length > 0 && <div><p className="font-medium text-text">{say("learn-ask.not-found-or-not-checked")}</p><ul className="mt-0.5 grid gap-1">{p.missing.map((s, i) => <li key={i}><Inline text={s} /></li>)}</ul></div>}
      </div>
    </details>
  );
}

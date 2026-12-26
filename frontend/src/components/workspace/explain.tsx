"use client";
import { rich, say } from "@/lib/say";
import { X } from "lucide-react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button, Empty, ErrorState, IconButton, LevelPicker, SkeletonText, Sure } from "@/components/ui/basic";
import { CopyButton, Inline } from "@/components/ui/code";
import { api } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { firstFunction } from "@/lib/discover";
import { local, useAi, usePrefs } from "@/lib/hooks";
import { notAnalysed } from "@/lib/format";
import { rowForLine, type Selection } from "@/lib/selection";
import type { Explanation, FileData, Named, RepoFull } from "@/lib/types";
import { openCode, point, select, showRight, useWork } from "@/lib/workspace";
import { Story } from "@/components/learn/story";
import { ask } from "@/lib/workspace";
import { enclosing } from "@/lib/selection";
import { BehaviourPanel } from "./behaviour";
import { Block, Cite, Engine, Place } from "./shared";

/** Static analysis answers at once. If AI is allowed here, its version replaces that when it arrives. */
export function useExplanation(repo: RepoFull | undefined, selection: Selection | null, visible: boolean) {
  const level = usePrefs((s) => s.level), engine = useAi(), right = useWork((s) => s.right), words = useWork((s) => s.explainView === "words"), asked = visible && right === "explain" && words;
  const id = repo?.id ?? "", ai = !!repo?.ai_enabled && engine.configured;
  const query = (useAi: boolean) => ({
    queryKey: ["repo", id, "explain", selection?.path, selection?.whole ? "file" : `${selection?.start}-${selection?.end}`, level, useAi],
    queryFn: ({ signal }: { signal: AbortSignal }) => api.post<Explanation>(`/repositories/${id}/explain`, { path: selection!.path, start: selection!.start, end: selection!.end, whole_file: selection!.whole, level, ai: useAi }, undefined, signal),
    staleTime: Infinity, placeholderData: keepPreviousData,
  });
  const fast = useQuery({ ...query(false), enabled: !!id && !!selection && visible && ((right === "explain" && words) || right === "learn") });
  // A whole file is explained by AI only on request: opening files must not spend anything.
  const written = useQuery({ ...query(true), placeholderData: undefined, enabled: ai && !!selection && !selection.whole && asked });
  return { data: written.data ?? fast.data, fast, written, ai, stale: fast.isPlaceholderData && !written.data };
}

const VIEWS = [["story", say("explain.what-and-why")], ["words", say("explain.line-by-line")], ["behaviour", say("explain.effects-and-errors")]] as const;

export function ExplainPanel({ repo, file, selection, x }: { repo: string; file: FileData | undefined; selection: Selection | null; x: ReturnType<typeof useExplanation> }) {
  const { level, setLevel } = usePrefs(), d = x.data, view = useWork((s) => s.explainView), label = useAi().label;
  return (
    <div data-testid="explain-panel" data-level={d?.level} data-start={d?.start} data-end={d?.end} data-whole={d?.whole_file} aria-busy={x.stale}>
      <div className="sticky top-0 z-10 border-b border-line bg-panel px-5 py-2.5">
        <div role="radiogroup" aria-label={say("explain.kind-of-explanation")} onKeyDown={arrows()} className="flex gap-4 text-[0.8125rem]">
          {VIEWS.map(([id, name]) => <button key={id} type="button" role="radio" aria-checked={view === id} tabIndex={view === id ? 0 : -1} data-testid={`explain-view-${id}`} onClick={() => useWork.setState({ explainView: id })} className={cx("rounded-sm py-0.5", view === id ? "font-medium text-text underline decoration-accent decoration-2 underline-offset-4" : "text-muted hover:text-text")}>{name}</button>)}
        </div>
      </div>
      {/* Who it is written for is chosen once, so it does not stay in the way while reading. */}
      <div className="border-b border-line px-5 py-3">{view !== "behaviour" ? <LevelPicker value={level} onChange={setLevel} /> : <p className="text-xs text-muted">{say("explain.effects-errors-and-conditions-read-from")}</p>}</div>
      {selection?.whole && file && selection.path === file.path && <FirstSteps file={file} />}
      {view === "story" ? <StoryBeside repo={repo} file={file} selection={selection} /> : view === "behaviour" ? <BehaviourPanel repo={repo} file={file} selection={selection} /> : file && notAnalysed(file.note) && selection?.path === file.path ? <Empty className="px-5" title={say("explain.no-explanation-for-this-file")}>{rich("explain.the-next-import-tries-it-again", file.note)}</Empty> : x.fast.isError && !d ? <ErrorState className="m-4" title={say("explain.no-explanation-this-time")} error={x.fast.error} onRetry={() => void x.fast.refetch()} /> : !selection ? <Empty className="px-5" title={say("explain.nothing-selected")}>{say("explain.select-code-to-have-it-explained")}</Empty> : !d ? <div className="p-4"><SkeletonText lines={7} /></div> : (
        <div className={cx("transition-opacity", x.stale && "opacity-55")}>
          {x.written.isFetching && <p role="status" className="border-b border-line px-5 py-2 text-xs text-muted">{rich("explain.shown-from-static-analysis-is-writing", label)}</p>}
          {x.written.isError && <p className="border-b border-line px-5 py-2 text-xs text-muted">{rich("explain.did-not-answer-so-this-is", label, <button type="button" className="text-text underline underline-offset-3" onClick={() => void x.written.refetch()}>{say("explain.try-again")}</button>)}</p>}
          {d.notice && <p className="border-b border-line px-5 py-2 text-xs text-muted">{d.notice}</p>}
          <Body d={d} />
          <div className="flex items-center justify-between gap-2 border-t border-line px-5 py-3"><Engine name={d.engine} cached={d.cached} version={d.version} testid="explain-engine" /><CopyButton label={say("explain.copy-the-explanation")} text={asText(d)} /></div>
          {selection.whole && x.ai && <div className="px-5 pb-4"><Button size="sm" onClick={() => select(1, file?.lines ?? 1)}>{rich("explain.have-explain-the-file", label)}</Button></div>}
        </div>
      )}
    </div>
  );
}

/** The story of the function around the selection, or of the file. */
function StoryBeside({ repo, file, selection }: { repo: string; file: FileData | undefined; selection: Selection | null }) {
  const around = file && selection && !selection.whole && selection.path === file.path ? enclosing(file.symbols, selection.start).at(-1) : undefined;
  if (!selection || !file) return <Empty className="px-5" title={say("explain.choose-something-to-understand")}>{say("explain.select-lines-in-the-code-or")}</Empty>;
  return <Story key={`${file.path}:${around?.id ?? ""}`} dense repo={repo} of={around ? { symbol: around.id } : { path: file.path }} ask={(q) => { showRight("ask"); void ask(q, selection); }} />;
}

const STEPS = "rc-first-steps";
/** For someone who opened a file and does not know what to do next. Gone for good once it was used or closed. */
function FirstSteps({ file }: { file: FileData }) {
  const [on, setOn] = useState(() => !local.get(STEPS)), fn = firstFunction(file.symbols, file.endpoints);
  if (!on || !fn) return null;
  const done = () => { local.set(STEPS, "1"); setOn(false); };
  const go = (view: "words" | "behaviour") => { done(); useWork.setState({ explainView: view }); openCode(file.path, fn.start, fn.end); showRight("explain"); };
  return (
    <div data-testid="first-steps" className="m-4 rounded-lg border border-line-strong/50 bg-raised p-4 text-[0.8125rem] shadow-key">
      <div className="flex items-start justify-between gap-2"><p className="font-medium">{say("explain.select-any-lines-and-they-are")}</p><IconButton label={say("explain.close-this-hint")} className="-mt-1 -mr-1 size-6" onClick={done}><X className="size-3.5" /></IconButton></div>
      <p className="mt-0.5 text-muted">{say("explain.or-begin-with-one-function-of")}</p>
      <p className="mt-1.5 text-muted">{say("explain.right-click-a-name-to-see")}</p>
      <div className="mt-2.5 flex flex-wrap gap-1.5"><Button size="sm" className="max-w-full min-w-0 shrink" data-testid="first-steps-explain" onClick={() => go("words")}><span className="truncate">{rich("explain.explain", fn.name)}</span></Button><Button size="sm" className="max-w-full min-w-0 shrink" onClick={() => go("behaviour")}>{say("explain.what-it-does-and-needs")}</Button></div>
    </div>
  );
}

function Body({ d }: { d: Explanation }) {
  const cites = useMemo(() => new Map(d.citations.map((c) => [c.id, c])), [d.citations]);
  const cite = (id: string): ReactNode => { const c = cites.get(id); return c ? <Cite c={c} short /> : null; };
  const t = (text: string) => <Inline text={text} cite={cite} />;
  const unsure = [...d.limits, ...d.uncertain];
  return (
    <>
      <section className="px-5 pt-5 pb-5.5">
        <h2 className="mb-2 text-lg font-semibold tracking-[-0.012em] break-words">{d.title}</h2>
        <p data-testid="explain-simple" className="text-[0.9375rem] leading-[1.7]">{t(d.simple)}</p>
      </section>
      {d.lines.length > 0 && <Lines d={d} cite={cite} />}
      {d.purpose && !d.simple.startsWith(d.purpose) && <Block title={say("explain.why-it-exists")}><p>{t(d.purpose)}</p></Block>}
      {d.concepts.length > 0 && <Block title={say("explain.ideas-used-here")}><Names items={d.concepts} t={t} /></Block>}
      {d.inputs.length > 0 && <Block title={say("explain.what-goes-in")}><Names items={d.inputs} t={t} mono /></Block>}
      {(d.outputs.length > 0 || d.effects.length > 0) && <Block title={say("explain.what-comes-out")}>{d.outputs.length > 0 && <Names items={d.outputs} t={t} />}{d.effects.length > 0 && <ul className="mt-1.5 grid gap-1">{d.effects.map((e, i) => <li key={i} className="text-[0.8125rem] text-muted">{t(e)}</li>)}</ul>}</Block>}
      {d.repository_role && <Block title={say("explain.its-place-in-the-repository")}><p>{t(d.repository_role)}</p></Block>}
      {d.related.length > 0 && <Block title={say("explain.related-code")}><div className="grid gap-0.5">{d.related.slice(0, 8).map((r, i) => <Place key={i} path={r.path} start={r.start} end={r.end} title={r.name} note={`${r.relation === "uses" ? "used here" : "uses this"} · ${r.path}`} text={r.summary} aside={<Sure certainty={r.certainty} provenance={r.provenance} />} />)}</div></Block>}
      {d.execution.length > 0 && <Block title={say("explain.what-happens-in-order")}><ol className="grid gap-1.5">{d.execution.map((s, i) => <li key={i} className="grid grid-cols-[1.25rem_1fr] text-[0.8125rem]"><span className="text-faint tabular-nums">{i + 1}</span><span>{t(s)}</span></li>)}</ol></Block>}
      {d.edge_cases.length > 0 && <Block title={say("explain.cases-to-watch")}><ul className="grid gap-1">{d.edge_cases.map((e, i) => <Pointed key={i} path={d.path} line={e.line}>{t(e.text)}</Pointed>)}</ul></Block>}
      {d.example && <Block title={say("explain.example")}><p className="whitespace-pre-wrap">{t(d.example)}</p></Block>}
      {d.complexity && <Block title={say("explain.cost")}><p>{t(d.complexity)}</p></Block>}
      {unsure.length > 0 && <Block title={say("explain.what-is-uncertain")}><ul className="grid gap-1.5 border-l border-dashed border-line-strong pl-3 text-[0.8125rem] text-muted">{unsure.map((u, i) => <li key={i}>{t(u)}</li>)}</ul></Block>}
      {d.citations.length > 0 && <Block title={say("explain.sources-given-to-the-writer")}><div className="flex flex-wrap gap-1">{d.citations.map((c) => <Cite key={c.id} c={c} />)}</div></Block>}
    </>
  );
}

/** Each row belongs to lines of code. Pointing at one marks the other. */
function Lines({ d, cite }: { d: Explanation; cite: (id: string) => ReactNode }) {
  const cursor = useWork((s) => s.cursor), here = useWork((s) => s.path === d.path), pointed = useWork((s) => s.pointed);
  const active = here ? rowForLine(d.lines, cursor) : -1, box = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (active < 0 || pointed || box.current?.contains(document.activeElement)) return;
    const row = box.current?.children[active], pane = row?.closest("[data-scroll]");
    if (!row || !pane) return;
    const r = row.getBoundingClientRect(), p = pane.getBoundingClientRect();
    // Only follow the cursor once the reader is already among the rows.
    if (box.current!.getBoundingClientRect().top < p.top + 105 && (r.top < p.top + 115 || r.bottom > p.bottom)) pane.scrollBy({ top: r.top - p.top - p.height / 2, behavior: "smooth" });
  }, [active, pointed]);
  return (
    <section className="border-t border-line py-4">
      <h3 className="mb-2 px-5 text-[0.8125rem] font-semibold">{d.whole_file ? say("explain.part-by-part") : say("explain.line-by-line")}</h3>
      <ol ref={box}>
        {d.lines.map((l, i) => {
          const range = { start: l.start, end: l.end };
          return (
            <li key={i}>
              <button type="button" data-testid="explain-line" data-start={l.start} data-end={l.end} onMouseEnter={() => point(range)} onMouseLeave={() => point(null)} onFocus={() => point(range)} onBlur={() => point(null)}
                onClick={() => useWork.setState((s) => ({ pane: "code", cursor: l.start, reveal: { path: d.path, ...range, nonce: (s.reveal?.nonce ?? 0) + 1000 } }))}
                className={cx("grid w-full grid-cols-[2.75rem_1fr] gap-2.5 py-1.5 pr-5 text-left text-[0.875rem] leading-[1.55] outline-offset-[-2px]", i === active ? "bg-marker-wash shadow-[inset_2px_0_0_var(--marker-text)]" : "hover:bg-hover")}>
                <span className="pt-px text-right font-mono text-2xs text-faint">{l.end > l.start ? `${l.start}–${l.end}` : l.start}</span>
                <span style={{ paddingLeft: Math.min(l.depth, 5) * 10 }}><Inline text={l.text} cite={() => null} /></span>
              </button>
              {/\[E\d+\]/.test(l.text) && <span className="flex flex-wrap pl-[3.25rem]">{[...l.text.matchAll(/\[(E\d+)\]/g)].map((m, k) => <span key={k}>{cite(m[1]!)}</span>)}</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

const Names = ({ items, t, mono }: { items: Named[]; t: (s: string) => ReactNode; mono?: boolean }) => (
  <dl className="grid gap-2">{items.map((x, i) => <div key={i}><dt className={cx("text-[0.8125rem] font-medium", mono && "font-mono text-xs break-all")}>{x.name}</dt><dd className="text-[0.8125rem] text-muted">{t(x.text)}</dd></div>)}</dl>
);

function Pointed({ line, children }: { path: string; line: number; children: ReactNode }) {
  return (
    <li><button type="button" className="-mx-1.5 grid w-full grid-cols-[2rem_1fr] rounded-md px-1.5 py-1 text-left text-[0.8125rem] hover:bg-hover" onMouseEnter={() => point({ start: line, end: line })} onMouseLeave={() => point(null)} onFocus={() => point({ start: line, end: line })} onBlur={() => point(null)} onClick={() => useWork.setState({ pane: "code" })}><span className="font-mono text-2xs leading-5 text-faint">{line}</span><span>{children}</span></button></li>
  );
}

function asText(d: Explanation): string {
  const part = (title: string, lines: string[]) => (lines.length ? `\n## ${title}\n${lines.join("\n")}\n` : "");
  return `# ${d.title}\n${d.path}, lines ${d.start}-${d.end}\n\n${d.simple}\n${part(say("explain.line-by-line"), d.lines.map((l) => `- ${l.start}${l.end > l.start ? `-${l.end}` : ""}: ${l.text}`))}${part(say("explain.its-place-in-the-repository"), d.repository_role ? [d.repository_role] : [])}${part(say("explain.cases-to-watch"), d.edge_cases.map((e) => `- Line ${e.line}: ${e.text}`))}${part(say("explain.what-is-uncertain"), [...d.limits, ...d.uncertain].map((u) => `- ${u}`))}\nWritten by ${d.engine}, version ${d.version}.\n`;
}

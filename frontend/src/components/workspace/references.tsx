"use client";
import { rich, say } from "@/lib/say";
import { ChevronDown, ChevronRight, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState, type KeyboardEvent } from "react";
import { Button, ErrorState, IconButton, SearchInput, SkeletonText, Sure } from "@/components/ui/basic";
import { CodeBlock } from "@/components/ui/code";
import { symbolProps } from "@/components/ui/symbol-menu";
import { cx } from "@/lib/cx";
import { countKinds, KINDS, num, plural, where } from "@/lib/format";
import { fileQuery, useDebounced, useRepoData } from "@/lib/hooks";
import type { Impact, Owner, References } from "@/lib/types";
import { RenameButton } from "./rename";
import { lookUp, openCode, useWork, type LookUp } from "@/lib/workspace";

export const OwnerLine = ({ owner }: { owner: Owner | null | undefined }) => (owner?.owners.length ? <button type="button" onClick={() => openCode(owner.path, owner.line)} title={say("references.from-line", owner.path, owner.line)} className="rounded-sm text-2xs text-faint hover:text-text">{rich("references.owned-by", owner.owners.join(", "))}</button> : null);

/** Every use of a name, file by file. Places that only contain the word are kept apart: they are not uses. */
export function Uses({ repo, subject }: { repo: string; /** What the selection is about, when nothing else was looked up. */ subject: LookUp | null }) {
  const pinned = useWork((s) => s.lookUp), at = pinned ?? subject;
  const [typed, setTyped] = useState(""), file = useDebounced(typed.trim(), 220), [kind, setKind] = useState(""), [page, setPage] = useState(1);
  const ask: Record<string, string | number> = !at ? {} : at.id ? { symbol_id: at.id } : { path: at.path, line: at.line, name: at.name, ...(at.column ? { column: at.column } : {}) };
  const q = useRepoData<References>(repo, "references", { ...ask, ...(file ? { file } : {}), ...(kind ? { kind } : {}), page }, { enabled: !!at, keep: true }), d = at ? q.data : undefined, id = d?.symbol?.id;
  const missed = useRepoData<Impact>(repo, `impact/${id}`, undefined, { enabled: !!id }).data?.unresolved;
  if (!at) return <p className="p-4 text-[0.8125rem] text-muted">{say("references.choose-a-function-a-type-or")}</p>;
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-4"><SkeletonText lines={7} /></div>;
  const pick = (k: string) => { setKind(k === kind ? "" : k); setPage(1); };
  const walk = (e: KeyboardEvent<HTMLElement>) => { // Arrow keys go through the lines, whichever file they are in.
    const rows = [...e.currentTarget.querySelectorAll<HTMLElement>("[data-use]")], i = rows.indexOf(document.activeElement as HTMLElement), to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: rows.length - 1 }[e.key];
    if (i < 0 || to === undefined || !rows[to]) return;
    e.preventDefault();
    rows[to].focus();
  };
  const keep = () => { if (!pinned) useWork.setState({ lookUp: at }); }; // The list stays while the reader visits its places.
  return (
    <div data-testid="references" data-name={d.name} aria-busy={q.isPlaceholderData}>
      <div className="border-b border-line px-5 py-3">
        <div className="flex items-start justify-between gap-2"><h2 className="text-sm font-medium break-all" {...symbolProps(d.symbol)}>{rich("references.uses-of", d.name || at.name)}</h2>{pinned && <IconButton label={say("references.go-back-to-the-selection")} className="-mt-1 size-6" data-testid="references-release" onClick={() => lookUp(null)}><X className="size-3.5" /></IconButton>}</div>
        <p className="mt-0.5 text-[0.8125rem] text-muted">{d.links ? <>{countKinds(Object.fromEntries(Object.entries(d.counts).filter(([k]) => k !== "mention")))}{d.pages === 1 && !d.truncated && ` in ${plural(d.files.filter((f) => f.links.length).length, "file")}`}.</> : say("references.no-use-was-found")}{!!missed?.count && <span data-testid="unresolved"> {missed.text}</span>}</p>
        {!!id && d.candidates.length < 2 && d.symbol?.kind !== "constructor" && /^[\w$]+$/.test(d.name) && <RenameButton key={id} repo={repo} id={id} name={d.name} />}
        {d.candidates.length > 1 && <div className="mt-3 border-l border-dashed border-line-strong pl-3"><p className="text-xs text-muted">{say("references.which-one-is-meant-is-not")}</p>{d.candidates.slice(0, 6).map((s) => <button key={s.id} type="button" onClick={() => lookUp({ id: s.id, path: s.path, line: s.start, name: s.name })} className="block w-full rounded-sm px-1 py-0.5 text-left text-xs hover:bg-hover"><span className="font-medium">{s.name}</span> <span className="text-faint">{where(s.path, s.start)}</span></button>)}</div>}
        {(d.file_count > 3 || !!file || !!kind) && <div className="mt-2.5"><SearchInput aria-label={say("references.only-files-whose-path-contains")} placeholder={say("references.only-in-files-such-as-tests")} value={typed} onChange={(e) => { setTyped(e.target.value); setPage(1); }} data-testid="references-filter" /></div>}
        {Object.keys(d.counts).length + (d.mentions ? 1 : 0) > 1 && <div role="group" aria-label={say("references.only-this-kind")} className="mt-2 flex flex-wrap gap-1">{[...Object.entries(d.counts).filter(([k]) => k !== "mention"), ...(d.mentions ? [["mention", d.mentions] as [string, number]] : [])].map(([k, n]) => <button key={k} type="button" aria-pressed={kind === k} data-testid={`references-kind-${k}`} onClick={() => pick(k)} className={cx("rounded-sm border px-1.5 py-0.5 text-xs", kind === k ? "border-line-strong bg-hover font-medium" : "border-line text-muted hover:text-text", k === "mention" && "border-dashed")}>{k === "mention" ? say("references.only-the-word") : KINDS[k] ?? k} {num(n)}</button>)}</div>}
      </div>
      {!d.files.length ? <p className="p-4 text-[0.8125rem] text-muted">{rich("references.nothing-matches", file ? say("references.in-files-such-as", file) : "")}</p> : (
        <div onKeyDown={walk}>{d.files.map((f) => (
          <section key={f.path} data-testid="references-file" data-path={f.path} className="border-b border-line py-2">
            <h3 className="flex items-baseline gap-2 px-5 text-xs"><span className="min-w-0 truncate font-medium" title={f.path}>{f.path}</span><span className="shrink-0 text-faint tabular-nums">{f.links.length || ""}{f.test && say("references.test")}</span><span className="ml-auto shrink-0"><OwnerLine owner={f.owner} /></span></h3>
            {f.links.map((l, i) => <UseRow key={i} repo={repo} path={f.path} line={l.line} text={l.text} before={keep} note={`${l.symbol?.name ?? say("references.this-file")} ${KINDS[l.kind] ?? l.kind} it`} aside={<Sure certainty={l.certainty} provenance={l.provenance} />} />)}
            {f.mentions.length > 0 && <div className="mt-1 ml-4 border-l border-dashed border-line-strong"><p className="pl-2 text-2xs text-faint">{say("references.only-the-word-2")}{f.checked ? "" : say("references.perhaps-in-a-comment")}</p>{f.mentions.map((m, i) => <UseRow key={i} repo={repo} path={f.path} line={m.line} text={m.text} before={keep} mention />)}</div>}
          </section>
        ))}</div>
      )}
      {d.pages > 1 && <div className="flex items-center justify-between px-5 py-2 text-xs text-muted"><Button size="sm" disabled={d.page <= 1} onClick={() => setPage(d.page - 1)}>{say("references.before")}</Button><span>{rich("references.page-of", d.page, d.pages)}</span><Button size="sm" disabled={d.page >= d.pages} onClick={() => setPage(d.page + 1)}>{say("references.next")}</Button></div>}
      {(d.limits.length > 0 || d.truncated) && <div className="grid gap-1 px-5 py-3 text-xs text-muted">{d.limits.map((t, i) => <p key={i}>{t}</p>)}{d.truncated && <p>{say("references.there-is-more-than-can-be")}</p>}</div>}
    </div>
  );
}

function UseRow({ repo, path, line, text, note, aside, mention, before }: { repo: string; path: string; line: number; text: string; note?: string; aside?: React.ReactNode; mention?: boolean; before: () => void }) {
  const [on, setOn] = useState(false), here = useWork((s) => s.path === path && s.selection?.start === line && !s.selection.whole), Icon = on ? ChevronDown : ChevronRight;
  return (
    <div data-testid={mention ? "mention" : "use"} data-line={line}>
      <div className={cx("flex items-start gap-1 pr-4", mention ? "pl-1" : "pl-2", here && "bg-marker-wash")}>
        <button type="button" tabIndex={-1} aria-expanded={on} aria-label={say("references.the-lines-around-line", on ? "Hide" : "Show", line)} onClick={() => setOn(!on)} className="mt-0.5 rounded-sm p-1 text-faint hover:text-text"><Icon className="size-3" /></button>
        <button type="button" data-use aria-current={here || undefined} onClick={() => { before(); openCode(path, line); }} onKeyDown={(e) => { if (e.key === " " || e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); setOn(e.key === " " ? !on : e.key === "ArrowRight"); } }} className="min-w-0 flex-1 rounded-sm py-0.5 text-left hover:bg-hover">
          <span className="flex gap-2"><span className="w-7 shrink-0 text-right font-mono text-2xs leading-5 text-faint">{line}</span><code className={cx("truncate text-xs leading-5", mention && "text-muted")}>{text}</code></span>{note && <span className="block truncate pl-9 text-2xs text-faint">{note}</span>}
        </button>
        {aside && <span className="shrink-0 pt-1">{aside}</span>}
      </div>
      {on && <Peek repo={repo} path={path} line={line} />}
    </div>
  );
}

/** The lines around a place, without leaving where you are. */
function Peek({ repo, path, line }: { repo: string; path: string; line: number }) {
  const q = useQuery(fileQuery(repo, path)), all = q.data?.content.split("\n"), from = Math.max(1, line - 3);
  return <div data-testid="peek" className="mx-4 my-1 overflow-hidden rounded-md border border-line bg-bg">{q.isError ? <p className="p-2 text-xs text-muted">{q.error.message}</p> : !all ? <div className="p-2"><SkeletonText lines={3} /></div> : <CodeBlock code={all.slice(from - 1, line + 4).join("\n")} language={q.data!.language} start={from} marked={{ start: line, end: line }} />}</div>;
}

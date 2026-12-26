"use client";
import { say } from "@/lib/say";
import { PartOf } from "@/components/graph/flows";
import { SummaryDrill } from "@/components/app/summary-drill";
import { Empty, ErrorState } from "@/components/ui/basic";
import { useRepoData } from "@/lib/hooks";
import type { Selection } from "@/lib/selection";
import type { Catalogue, Context, FileData } from "@/lib/types";
import { openCode, useWork } from "@/lib/workspace";
import { OwnerLine } from "./references";
import { Block, EndpointRow, LinkRow, More, SymbolRow, Waiting } from "./shared";

export function useContextFor(repo: string, s: Selection | null, lines: number | undefined) {
  return useRepoData<Context>(repo, "context", { path: s?.path ?? "", start: s?.whole ? 1 : (s?.start ?? 1), end: s?.whole ? Math.max(1, lines ?? 1) : (s?.end ?? 1) }, { enabled: !!s && (!s.whole || lines !== undefined), keep: true });
}

export function ContextPanel({ repo, file, selection }: { repo: string; file: FileData | undefined; selection: Selection | null }) {
  const q = useContextFor(repo, selection, file?.lines), d = q.data;
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <Waiting lines={6} />;
  const around = [...d.enclosing].reverse();
  return (
    <div data-testid="context-panel">
      <Block title={say("context.where-you-are")}>
        <ol className="grid gap-0">
          {d.module && <Level depth={0} label={say("context.folder")} title={d.module.name} text={say("context.layer", d.module.layer, d.module.summary)} onClick={() => useWork.setState({ folder: d.module!.path, left: "files", leftOpen: true })} />}
          <Level depth={1} label={say("context.file")} title={d.file.path.split("/").at(-1)!} text={d.file.summary} onClick={() => openCode(d.file.path)} current={!around.length} />
          {d.file.owner && <li className="pl-5"><OwnerLine owner={d.file.owner} /></li>}
          {around.map((s, i) => <Level key={s.id} depth={2 + i} label={s.kind} title={s.name} text={s.summary} onClick={() => openCode(s.path, s.start, s.end)} current={i === around.length - 1} />)}
        </ol>
      </Block>
      {d.focus && <PartOfBlock repo={repo} symbol={d.focus.id} />}
      {d.endpoints.length > 0 && <Block title={say("context.reached-through")}><More items={d.endpoints}>{(e) => <EndpointRow key={e.id} endpoint={e} />}</More></Block>}
      {d.focus && <Block title={say("context.what-uses", d.focus.name)}><More items={d.used_by} empty={say("context.nothing-in-this-repository-was-found")}>{(l, i) => <LinkRow key={i} link={l} />}</More></Block>}
      {!d.focus && d.inside.length > 0 && <Block title={say("context.defined-here")}><More items={d.inside}>{(s) => <SymbolRow key={s.id} symbol={s} />}</More></Block>}
      {!d.focus && <Block title={say("context.files-that-import-this-one")}><More items={d.imported_by} empty={say("context.no-other-file-imports-it")}>{(l, i) => <LinkRow key={i} link={l} />}</More></Block>}
      <SummaryDrill key={d.file.path} repo={repo} start={{ level: "file", key: d.file.path }} wrap={(x) => <Block title={say("context.zoom-out-or-in")}>{x}</Block>} />
      {!d.focus && !d.inside.length && !d.imported_by.length && <Empty className="px-5" title={say("context.little-is-connected-here")}>{say("context.this-file-has-no-symbols-or")}</Empty>}
    </div>
  );
}

/** Shown only when the function belongs to a flow, so the heading must wait for the answer. */
function PartOfBlock({ repo, symbol }: { repo: string; symbol: number }) {
  const d = useRepoData<Catalogue>(repo, "catalogue", { symbol_id: symbol, limit: 20 }).data;
  return d?.flows.some((f) => f.at?.length && f.symbol.id !== symbol) ? <Block title={say("context.part-of-what-the-program-does")}><PartOf repo={repo} symbol={symbol} /></Block> : null;
}

const Level = ({ depth, label, title, text, onClick, current }: { depth: number; label: string; title: string; text: string; onClick: () => void; current?: boolean }) => (
  <li style={{ paddingLeft: depth * 12 }}>
    <button type="button" onClick={onClick} aria-current={current || undefined} className={`w-full rounded-sm px-2 py-1 text-left ${current ? "bracketed" : "border-l border-line hover:bg-hover"}`}><span className="text-[0.8125rem] font-medium break-all">{title}</span> <span className="text-2xs text-faint">{label}</span><span className="block text-xs text-muted">{text}</span></button>
  </li>
);

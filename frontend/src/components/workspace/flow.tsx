"use client";
import { rich, say } from "@/lib/say";
import { ControlRail } from "@/components/graph/control-rail";
import { FlowTree } from "@/components/graph/flow-tree";
import { FlowList, PartOf } from "@/components/graph/flows";
import { ImpactView } from "@/components/graph/impact";
import { ErrorState, segment, segments, SkeletonText, Tip } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { isMissing } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { plural } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Selection } from "@/lib/selection";
import { baseName } from "@/lib/tree";
import type { ControlFlow, FileData, FileSymbol, Flow, Impact, PathImpact } from "@/lib/types";
import { goTo, openCode, point, useWork, type FlowPart, type LinkPart } from "@/lib/workspace";
import { useContextFor } from "./context";
import { IS_TYPE } from "./scope";
import { Block, LinkRow, More, Waiting } from "./shared";
import { Uses } from "./references";
import { Values } from "./values";

const FUNCTION = /function|method|constructor/;

export function FlowPanel({ repo, file, selection }: { repo: string; file: FileData | undefined; selection: Selection | null }) {
  const context = useContextFor(repo, selection, file?.lines), found = context.data?.focus, focus = found && (FUNCTION.test(found.kind) || IS_TYPE.test(found.kind)) ? found : null;
  const part = useWork((s) => s.flowPart), following = useWork((s) => s.following), values = useWork((s) => s.values);
  const flow = useRepoData<Flow>(repo, `flow/${focus?.id}`, undefined, { enabled: !!focus && part === "calls" });
  if (context.isError) return <ErrorState className="m-4" error={context.error} onRetry={() => void context.refetch()} />;
  if (!context.data) return <Waiting lines={6} />;
  if (!focus && following && part === "values") return <div data-testid="flow-panel"><Parts now={part} /><Values repo={repo} path={following.path} line={following.line} /></div>;
  if (!focus) {
    const own = (file?.symbols ?? []).filter((s) => FUNCTION.test(s.kind));
    return (
      <div data-testid="flow-panel">
        {own.length > 0 && <Block title={say("flow.choose-a-function-in-this-file")}><More items={own} first={10}>{(s) => <Pick key={s.id} symbol={s} path={file!.path} />}</More></Block>}
        <Block title={say("flow.or-follow-what-the-program-does")}><FlowList repo={repo} narrow /></Block>
      </div>
    );
  }
  const fn = FUNCTION.test(focus.kind), head = file?.symbols.find((s) => s.id === focus.id)?.line ?? focus.start; // A decorator above the function is not inside it.
  const line = focus.path === selection?.path ? Math.max(selection.start, head) : head;
  return (
    <div data-testid="flow-panel">
      <Parts now={part} why={{ inside: fn ? "" : say("flow.is-a-choose-a-function-to", focus.name, focus.kind), values: !fn ? say("flow.choose-a-function-to-follow-its") : !following && values && !values.names.length && file?.path === focus.path ? values.reason : "" }} />
      {part === "calls" ? <Block title={say("flow.from-start-to-end")}>{fn && <div className="mb-3"><PartOf repo={repo} symbol={focus.id} /></div>}{flow.isError ? <ErrorState error={flow.error} onRetry={() => void flow.refetch()} /> : !flow.data ? <SkeletonText lines={5} /> : <FlowTree flow={flow.data} />}</Block>
        : !fn && !(part === "values" && following) ? <p className="p-4 text-[0.8125rem] text-muted">{rich("flow.choose-a-function-to-look-inside", focus.name, focus.kind)}</p>
          : part === "inside" ? <Control repo={repo} path={focus.path} line={line} /> : <Values key={focus.id} repo={repo} path={focus.path} line={line} />}
    </div>
  );
}

const PARTS: { id: FlowPart; label: string; title: string }[] = [{ id: "calls", label: say("flow.calls"), title: say("flow.what-runs-in-which-order-and") }, { id: "inside", label: say("flow.inside"), title: say("flow.decisions-loops-and-ways-out-of") }, { id: "values", label: say("flow.values"), title: say("flow.where-one-value-comes-from-and") }];
function Parts({ now, why }: { now: FlowPart; /** Reasons why a part has nothing to show here. */ why?: Partial<Record<FlowPart, string>> }) {
  return (
    <div className="sticky top-0 z-10 border-b border-line bg-panel px-5 py-2.5">
      <div role="radiogroup" aria-label={say("flow.part-of-the-execution")} onKeyDown={arrows()} className={cx(segments, "flex")}>
        {PARTS.map((p) => {
          const off = now !== p.id && !!why?.[p.id]; // Still reachable by keyboard, so that the reason can be read.
          return <Tip key={p.id} label={off ? why![p.id] : p.title}><button type="button" role="radio" aria-checked={now === p.id} aria-disabled={off || undefined} tabIndex={now === p.id ? 0 : -1} data-testid={`flow-part-${p.id}`} onClick={() => !off && useWork.setState({ flowPart: p.id })} className={cx("flex-1 px-2 py-1 text-xs aria-disabled:cursor-default aria-disabled:opacity-60", segment(now === p.id))}>{p.label}</button></Tip>;
        })}
      </div>
    </div>
  );
}

const Pick = ({ symbol: s, path }: { symbol: FileSymbol; path: string }) => <button type="button" onClick={() => openCode(path, s.start, s.end)} className="rounded-md px-1.5 py-1 text-left hover:bg-hover"><span className="text-[0.8125rem] font-medium">{s.name}</span><span className="block text-xs text-muted">{s.summary}</span></button>;

// ---- inside one function ----------------------------------------------------------
function Control({ repo, path, line }: { repo: string; path: string; line: number }) {
  const q = useRepoData<ControlFlow>(repo, "control-flow", { path, line }), d = q.data;
  if (q.isError && isMissing(q.error)) return null;
  return (
    <Block title={say("flow.inside-this-function")} testid="control-flow">
      {q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !d ? <SkeletonText /> : !d.supported ? <p className="text-[0.8125rem] text-muted">{d.reason || say("flow.this-language-is-not-covered-yet")}</p> : (
        <>
          <p className="mb-2 text-[0.8125rem] text-muted">{d.complexity <= 1 ? say("flow.one-path-from-start-to-end") : say("flow.from-start-to-end-2", plural(d.complexity, "independent path"))}</p>
          <ControlRail flow={d} onPoint={point} onOpen={(start, end) => goTo(path, start, end)} />
          {d.truncated && <p className="mt-2 text-xs text-muted">{say("flow.the-function-is-long-so-only")}</p>}
          {d.notes.filter(Boolean).map((n, i) => <p key={i} className="mt-2 text-xs text-muted"><Inline text={n} /></p>)}
        </>
      )}
    </Block>
  );
}

// ---- dependencies ------------------------------------------------------------------
const LINKS: { id: LinkPart; label: string; title: string }[] = [{ id: "uses", label: say("flow.used-by"), title: say("flow.every-place-that-uses-it") }, { id: "change", label: say("flow.if-it-changes"), title: say("flow.what-a-change-can-reach-and") }, { id: "needs", label: say("flow.relies-on"), title: say("flow.what-it-uses-itself") }];

export function DependenciesPanel({ repo, file, selection }: { repo: string; file: FileData | undefined; selection: Selection | null }) {
  const part = useWork((s) => s.linkPart), pinned = useWork((s) => s.lookUp), context = useContextFor(repo, selection, file?.lines), d = context.data, focus = d?.focus, path = selection?.path ?? "";
  const one = useRepoData<Impact>(repo, `impact/${focus?.id}`, undefined, { enabled: !!focus && part === "change" }), whole = useRepoData<PathImpact>(repo, "impact", { path }, { enabled: !!d && !focus && !!path && part === "change" });
  const impact = focus ? one : whole, name = focus?.name ?? baseName(path);
  const choice = (
    <div className="sticky top-0 z-10 border-b border-line bg-panel px-5 py-2.5"><div role="radiogroup" aria-label={say("flow.which-links")} onKeyDown={arrows()} className={cx(segments, "flex")}>
      {LINKS.map((p) => <button key={p.id} type="button" role="radio" aria-checked={part === p.id} tabIndex={part === p.id ? 0 : -1} title={p.title} data-testid={`links-part-${p.id}`} onClick={() => useWork.setState({ linkPart: p.id })} className={cx("flex-1 px-2 py-1 text-xs", segment(part === p.id))}>{p.label}</button>)}
    </div></div>
  );
  return (
    <div data-testid="dependencies-panel">
      {choice}
      {context.isError && !(part === "uses" && pinned) ? <ErrorState className="m-4" error={context.error} onRetry={() => void context.refetch()} /> : !d && !(part === "uses" && pinned) ? <Waiting lines={6} />
        : part === "uses" ? (focus || pinned ? <Uses key={pinned ? `${pinned.id ?? ""}${pinned.path}:${pinned.line}:${pinned.name}` : focus!.id} repo={repo} subject={focus ? { id: focus.id, path: focus.path, line: focus.start, name: focus.name } : null} />
          : <Block title={say("flow.files-that-import", name)}><More items={d!.imported_by} first={12} empty={say("flow.no-other-file-imports-it-choose")}>{(l, i) => <LinkRow key={i} link={l} />}</More></Block>)
          : part === "change" ? <Block title={say("flow.if-you-change", name)}>{impact.isError ? <ErrorState error={impact.error} onRetry={() => void impact.refetch()} /> : !impact.data ? <SkeletonText /> : <ImpactView key={focus?.id ?? path} name={name} impact={impact.data} />}</Block>
            : <><Block title={say("flow.relies-on-2", name)}><More items={d!.uses} first={12} empty={say("flow.nothing-else-in-this-repository")}>{(l, i) => <LinkRow key={i} link={l} />}</More></Block><Block title={say("flow.its-file-imports")}><More items={d!.imports} empty={say("flow.nothing-from-this-repository")}>{(l, i) => <LinkRow key={i} link={l} />}</More></Block></>}
    </div>
  );
}

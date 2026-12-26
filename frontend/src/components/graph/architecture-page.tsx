"use client";
import { rich, say } from "@/lib/say";
import { ArrowUpRight, List, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useMemo, useState } from "react";
import { NoRepo, RepoGone } from "@/components/app/overview-page";
import { Button, ButtonLink, Empty, ErrorState, IconButton, Legend, SearchInput, Skeleton, SkeletonText, Sure } from "@/components/ui/basic";
import { Address, doubtOf } from "@/components/workspace/shared";
import { LayerTile, PAGE_ICON } from "@/components/ui/glyph";
import { symbolProps } from "@/components/ui/symbol-menu";
import { isMissing } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { KINDS, num, plural } from "@/lib/format";
import { local, useDebounced, useMedia, useRepo, useRepoData, useRepoId } from "@/lib/hooks";
import { mostConnected } from "@/lib/ranking";
import { familyOf } from "@/lib/relations";
import { codeHref, repoHref } from "@/lib/links";
import { baseName } from "@/lib/tree";
import type { Architecture, ArchNode, Catalogue, Flow, Impact, PathImpact, SearchResult, SymbolRef } from "@/lib/types";
import { mainFlow } from "@/lib/discover";
import { FlowTree } from "./flow-tree";
import { AccessView } from "./access";
import { Across } from "./across";
import { FlowList } from "./flows";
import { HistoryView } from "./history";
import { FamilyIcon } from "./cable";
import { Graph, type GEdge, type GNode } from "./graph";
import { MapView } from "@/components/map/map-view";
import { ImpactView } from "./impact";
import { Lifecycle } from "./lifecycle";
import { Pasted } from "./pasted";
import { ReachView } from "./reach";
import { RulesView } from "./rules";

const VIEWS = [
  { id: "map", label: say("architecture-page.map"), about: say("architecture-page.from-the-whole-system-down-to") }, { id: "calls", label: say("architecture-page.calls"), about: say("architecture-page.functions-and-who-calls-them") },
  { id: "data", label: say("architecture-page.data"), about: say("architecture-page.what-is-stored-and-how-it") },
  { id: "infrastructure", label: say("architecture-page.infrastructure"), about: say("architecture-page.containers-workloads-cloud-resources-and-pipelin") },
  { id: "flow", label: say("architecture-page.execution-flow"), about: say("architecture-page.one-operation-from-beginning-to-end") }, { id: "api", label: "API", about: say("architecture-page.each-endpoint-who-sends-requests-to") },
  { id: "access", label: say("architecture-page.sign-in"), about: say("architecture-page.which-addresses-ask-who-is-there") }, { id: "events", label: say("architecture-page.events"), about: say("architecture-page.what-is-announced-or-queued-who") },
  { id: "impact", label: say("architecture-page.change-impact"), about: say("architecture-page.what-a-change-to-a-function") },
  { id: "history", label: say("architecture-page.size-and-history"), about: say("architecture-page.how-large-each-part-is-how") },
  { id: "rules", label: say("architecture-page.rules"), about: say("architecture-page.which-part-may-rely-on-which") },
] as const;
type View = (typeof VIEWS)[number]["id"];
/** Eleven views are too many to take in at once. Three questions sort them. */
const GROUPS: { title: string; views: View[] }[] = [
  { title: say("architecture-page.how-it-is-built"), views: ["map", "calls", "data", "infrastructure"] },
  { title: say("architecture-page.how-it-runs"), views: ["flow", "api", "access", "events"] },
  { title: say("architecture-page.changing-it"), views: ["impact", "history", "rules"] },
];
export type Go = (v: View, s?: number, more?: { path?: string; show?: string }) => void;

export function ArchitecturePage() {
  const id = useRepoId(), repo = useRepo(id), params = useSearchParams(), router = useRouter();
  const view = VIEWS.find((v) => v.id === params.get("view")) ?? VIEWS[0], symbol = Number(params.get("symbol")) || 0, path = params.get("path") ?? "", show = params.get("show") ?? "";
  const go: Go = (v, s, more) => router.push(repoHref("architecture", id, { view: v, symbol: s || undefined, ...more }), { scroll: false });
  const sided = useMedia("(min-width: 1024px)", true);
  if (!id) return <NoRepo />;
  if (repo.isError) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  const tab = (v: (typeof VIEWS)[number]) => {
    const on = v.id === view.id;
    return (
      <button type="button" role="tab" aria-selected={on} title={v.about} tabIndex={on ? 0 : -1} data-testid={`arch-view-${v.id}`} onClick={() => go(v.id, v.id === "flow" || v.id === "impact" ? symbol : undefined)}
        className={cx("relative h-10 shrink-0 px-2.5 text-[0.8125rem] outline-offset-[-3px] transition-colors max-sm:h-8.5 lg:h-8 lg:rounded-md lg:px-3 lg:text-left",
          on ? "font-semibold after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:bg-marker lg:selected lg:after:hidden" : "text-muted hover:text-text lg:hover:bg-hover")}>
        {v.label}
      </button>
    );
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
      <div className="flex shrink-0 items-center gap-4 border-b border-line px-3 lg:w-44 lg:flex-col lg:items-stretch lg:gap-0 lg:overflow-y-auto lg:border-r lg:border-b-0 lg:px-2 lg:py-2 min-[1440px]:w-52">
        <h1 className="sr-only">{say("architecture-page.architecture")}</h1>
        <div role="tablist" aria-label={say("architecture-page.view")} aria-orientation={sided ? "vertical" : undefined} onKeyDown={arrows()} className="flex min-w-0 flex-wrap lg:flex-col lg:flex-nowrap lg:gap-0.5">
          {GROUPS.map((g) => <Fragment key={g.title}><p role="presentation" aria-hidden className="hidden px-3 pt-4 pb-1 text-xs text-muted first:pt-1 lg:block">{g.title}</p>{g.views.map((id) => <Fragment key={id}>{tab(VIEWS.find((v) => v.id === id)!)}</Fragment>)}</Fragment>)}
        </div>
      </div>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {view.id === "flow" ? <FlowView key="flow" repo={id} symbol={symbol} show={show} go={go} /> : view.id === "impact" ? <ImpactPage key="impact" repo={id} symbol={symbol} path={symbol ? "" : path} pasted={show === "pasted"} go={go} />
          : view.id === "history" ? <HistoryView repo={id} /> : view.id === "rules" ? <RulesView repo={id} /> : view.id === "access" ? <AccessView repo={id} go={go} /> : view.id === "map" ? <MapView repo={id} goTo={(v, s, p) => go(v, s, p ? { path: p } : undefined)} /> : <Diagram key={`${view.id}-${symbol}`} repo={id} view={view.id} focus={view.id === "calls" ? symbol : 0} go={go} />}
      </div>
    </div>
  );
}

/** Boxes and lines drawn at first. More than about this many are specks on a laptop. */
const FIRST = 40, LINES = 45;
const WIDTH = { calls: 204, api: 250, data: 236, events: 220, infrastructure: 236 } as const;
type DiagramView = keyof typeof WIDTH;

function Diagram({ repo, view, focus, go }: { repo: string; view: DiagramView; focus: number; go: Go }) {
  const q = useRepoData<Architecture>(repo, "architecture", { view, ...(focus ? { focus } : {}) });
  const phone = useMedia("(max-width: 767px)"), [chosen, setChosen] = useState<string | null>(null), [asList, setAsList] = useState<boolean | null>(null);
  // Wide graphs shrink to specks on a phone, so these two open as a list there. The diagram is one press away.
  const list = asList ?? (phone && view !== "data"), d = q.data, node = d?.nodes.find((n) => n.id === chosen);
  const [limit, setLimit] = useState(FIRST), [near, setNear] = useState<ReadonlySet<string>>(new Set());
  // The best connected boxes come first. Choosing one from a list, or asking for its neighbours, adds those.
  const ends = useMemo(() => { // The addresses are the subject of the API view, so the first of them are drawn with what answers them, however few lines they have.
    const list = view === "api" ? (d?.nodes ?? []).filter((n) => n.type === "endpoint").slice(0, 14).map((n) => n.id) : [];
    return new Set([...list, ...list.flatMap((id) => d!.edges.filter((e) => e.source === id).slice(0, 1).map((e) => e.target))]);
  }, [d, view]);
  const drawn = useMemo(() => (d ? mostConnected(d.nodes, d.edges, limit, new Set([...ends, ...near, ...(chosen && d.nodes.some((n) => n.id === chosen) ? [chosen] : [])])) : []), [d, limit, near, chosen, ends]);
  const kept = drawn.map((n) => n.id).join("\n"); // Choosing a box that is drawn already must not lay out the graph again.
  const { nodes, edges } = useMemo(() => {
    const ids = new Set(kept.split("\n"));
    const nodes: GNode[] = (d?.nodes ?? []).filter((n) => ids.has(n.id)).map((n) => ({ id: n.id, label: `${n.label}, ${n.type}${n.type === "endpoint" && doubtOf(n) ? `, address inferred, ${doubtOf(n)}` : ""}`, width: WIDTH[view], height: sizeOf(n, view), layer: layerOf(n), quiet: n.type === "external" || (n.type === "endpoint" && !!doubtOf(n)), symbol: n.symbol_id && n.path ? { id: n.symbol_id, name: n.label, kind: n.type, path: n.path, start: n.line, end: n.end } : undefined, body: <Card n={n} view={view} /> }));
    const edges: GEdge[] = (d?.edges ?? []).filter((e) => ids.has(e.source) && ids.has(e.target)).map((e, _i, all) => ({ source: e.source, target: e.target, kind: e.kind, label: view === "calls" || view === "api" || all.length > LINES ? "" : e.label, certainty: e.certainty }));
    return { nodes, edges };
  }, [d, view, kept]);
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-4"><Skeleton className="h-[60vh] w-full" /></div>;
  if (!d.nodes.length) return <div className="min-h-0 flex-1 overflow-y-auto border-line bg-bg md:mx-2 md:mb-2 md:rounded-xl md:border"><Empty className="mx-auto w-fit px-6 py-10" title={{ calls: say("architecture-page.no-calls-were-linked"), api: say("architecture-page.no-http-endpoint-was-recognised"), data: say("architecture-page.no-stored-data-was-recognised"), events: say("architecture-page.no-events-queues-or-signals-were"), infrastructure: say("architecture-page.no-infrastructure-files-were-recognised") }[view]}>{view === "events" ? say("architecture-page.kafka-rabbitmq-celery-bull-redis-channels") : view === "infrastructure" ? say("architecture-page.dockerfiles-compose-kubernetes-terraform-and-git") : view === "data" ? say("architecture-page.models-from-common-libraries-and-sql") : view === "api" ? say("architecture-page.routes-of-common-web-frameworks-are") : say("architecture-page.the-index-holds-nothing-to-draw")}<span className="mt-4 flex flex-wrap justify-center gap-2"><ButtonLink size="sm" href={repoHref("architecture", repo, { view: "map" })}>{say("architecture-page.see-the-map-instead")}</ButtonLink>{view === "events" && <ButtonLink size="sm" variant="ghost" href={repoHref("architecture", repo, { view: "flow" })}>{say("architecture-page.follow-a-request")}</ButtonLink>}</span></Empty></div>;
  const layersInOrder = [...new Set(d.nodes.map((n) => n.layer || n.path?.split("/").slice(0, -1).join("/") || ""))];
  return (
    <div className="relative flex min-h-0 flex-1 gap-2 max-lg:flex-col md:px-2 md:pb-2">
      <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden border-line bg-bg md:rounded-xl md:border md:shadow-sheet">
        {list ? (
          <div data-testid="arch-list" className="absolute inset-0 overflow-y-auto p-4 pt-14">
            {layersInOrder.map((layer) => <section key={layer} className="mb-6"><h2 className="mb-1 text-xs text-muted">{layer || say("architecture-page.code")}</h2><ul className="sheet divide-y divide-line">{d.nodes.filter((n) => (n.layer || n.path?.split("/").slice(0, -1).join("/") || "") === layer).map((n) => {
              const out = d.edges.filter((e) => e.source === n.id);
              return <li key={n.id}><button type="button" onClick={() => setChosen(n.id)} className={cx("w-full px-4 py-2.5 text-left -outline-offset-2 transition-colors", chosen === n.id ? "bg-marker-wash" : "hover:bg-hover/70")}><span className="font-medium">{n.type === "endpoint" && doubtOf(n) ? <Address path={n.label} doubt={doubtOf(n)} /> : n.label}</span> <span className="text-xs text-faint">{meta(n)}</span>{describe(n) && <span className="block text-[0.8125rem] text-muted">{describe(n)}</span>}{out.length > 0 && <span className="block text-xs text-faint">{rich("architecture-page.to", out.map((e) => d.nodes.find((x) => x.id === e.target)?.label).join(", "))}</span>}</button></li>;
            })}</ul></section>)}
          </div>
        ) : <div data-testid="arch-graph" className="absolute inset-0"><Graph nodes={nodes} edges={edges} selected={chosen} onSelect={setChosen} label={say("architecture-page.diagram", view)} minZoom={0.1} readable={!phone && (view === "calls" || view === "api") ? 0.8 : undefined} /></div>}
        <div className="absolute top-3 left-3 flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => setAsList(!list)} data-testid="arch-list-toggle">{list ? <PAGE_ICON.architecture className="size-3.5" /> : <List className="size-3.5" />}{list ? say("architecture-page.diagram-2") : say("architecture-page.list")}</Button>
          {focus > 0 && <Button size="sm" onClick={() => go("calls")}>{say("architecture-page.show-the-busiest-functions")}</Button>}
          {!list && drawn.length < d.nodes.length && <span data-testid="arch-count" className="flex items-center gap-2 rounded-md border border-line bg-bg px-2.5 py-1 text-2xs text-muted shadow-key">{rich("architecture-page.the-best-connected-of", num(drawn.length), num(d.nodes.length))}<button type="button" data-testid="arch-more" onClick={() => setLimit((n) => n + FIRST)} className="rounded-sm text-text underline underline-offset-3">{rich("architecture-page.show-more", num(Math.min(FIRST, d.nodes.length - drawn.length)))}</button></span>}
        </div>
      </div>
      {node && <Detail repo={repo} n={node} d={d} go={go} choose={setChosen} hidden={d.edges.filter((e) => (e.source === node.id) !== (e.target === node.id)).map((e) => (e.source === node.id ? e.target : e.source)).filter((x) => !drawn.some((n) => n.id === x))} reveal={(ids) => setNear((s) => new Set([...s, ...ids, node.id]))} close={() => setChosen(null)} />}
    </div>
  );
}
const Line = ({ dashed }: { dashed?: boolean }) => <svg width="22" height="6" aria-hidden><line x2="22" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={dashed ? "4 3" : undefined} /></svg>;

const meta = (n: ArchNode) => n.meta?.replace(/^1 files\b/, "1 file");
const describe = (n: ArchNode) => n.detail || (n.type === "layer" && n.label === "Feature" ? say("architecture-page.folders-that-hold-one-feature-each") : "");

function sizeOf(n: ArchNode, view: DiagramView): number {
  if (view === "data") return 56 + Math.min(8, n.fields?.length ?? 0) * 18 + ((n.fields?.length ?? 0) > 8 ? 18 : 0);
  return 54;
}
/** The calls view tells no layer: a stored model is data there, everything else is logic. */
const layerOf = (n: ArchNode): string => n.layer || (n.type === "model" || n.type === "entity" ? "Data" : n.type === "external" ? "External" : n.type === "type" ? "" : "Logic");

function Card({ n, view }: { n: ArchNode; view: DiagramView }) {
  if (view === "data") return (
    <div className="text-xs"><div className="flex h-11 items-center gap-2 border-b border-line px-2"><LayerTile layer="Data" className="size-7 [&_svg]:size-3.5" /><span className="mr-auto truncate text-[0.8125rem] font-semibold">{n.label}</span><span className="truncate font-mono text-2xs text-faint">{n.meta}</span></div>
      <ul className="bg-bg/70 px-3 pt-1.5 pb-1.5">{n.fields?.slice(0, 8).map((f) => <li key={f.name} className="flex h-[18px] justify-between gap-2 font-mono text-2xs"><span className="truncate">{f.name}</span><span className="truncate text-faint">{f.type}</span></li>)}{(n.fields?.length ?? 0) > 8 && <li className="text-2xs text-faint">{rich("architecture-page.more", n.fields!.length - 8)}</li>}</ul></div>
  );
  return (
    <div className="flex h-full items-center gap-2.5 px-2.5"><LayerTile layer={layerOf(n)} kind={n.type === "function" || n.type === "type" || n.type === "client" ? "symbol" : undefined} method={n.type === "endpoint" ? n.label.split(" ")[0] : undefined} /><div className="flex min-w-0 flex-1 flex-col">
      <span className={cx("truncate text-[0.8125rem] font-medium", n.type === "endpoint" && "font-mono text-xs")}>{n.type === "endpoint" && doubtOf(n) ? <Address path={n.label.replace(/^[A-Z]+ /, "")} doubt={doubtOf(n)} /> : n.type === "endpoint" ? n.label.replace(/^[A-Z]+ /, "") : n.label}</span>
      <span className="truncate text-2xs text-faint" title={meta(n)}>{view === "calls" ? (n.path ?? "").split("/").slice(-2).join("/") : meta(n)}</span>
    </div></div>
  );
}

function Detail({ repo, n, d, go, choose, close, hidden, reveal }: { hidden: string[]; reveal: (ids: string[]) => void; repo: string; n: ArchNode; d: Architecture; go: Go; choose: (id: string) => void; close: () => void }) {
  const router = useRouter(), name = (id: string) => d.nodes.find((x) => x.id === id)?.label ?? id;
  const out = d.edges.filter((e) => e.source === n.id), into = d.edges.filter((e) => e.target === n.id);
  const links = (title: string, list: typeof out, other: "source" | "target") => list.length > 0 && (
    <div className="mt-4"><h3 className="mb-1 text-xs text-muted">{title}</h3><ul>{list.map((e, i) => <li key={i}><button type="button" onClick={() => choose(e[other])} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-hover"><FamilyIcon family={familyOf(e.kind)} className="size-3.5 shrink-0" /><span className="shrink-0 text-muted"><Line dashed={e.certainty === "inferred"} /></span><span className="min-w-0"><span className="block truncate text-[0.8125rem]">{name(e[other])}</span><span className="block truncate text-2xs text-faint">{e.label || KINDS[e.kind] || e.kind}{e.provenance ? `, ${e.provenance}` : ""}</span></span></button></li>)}</ul></div>
  );
  return (
    <aside data-testid="arch-detail" aria-label={say("architecture-page.about", n.label)} className="shrink-0 overflow-y-auto border border-line bg-panel shadow-sheet p-5 max-lg:h-[40%] md:rounded-xl lg:w-80">
      <div className="flex items-start justify-between gap-2"><h2 className="font-semibold break-all" {...symbolProps(n.symbol_id && n.path ? { id: n.symbol_id, name: n.label, kind: n.type, path: n.path, start: n.line, end: n.end } : null)}>{n.label}</h2><IconButton label={say("architecture-page.close")} onClick={close}><X className="size-4" /></IconButton></div>
      <p className="mt-0.5 text-xs break-all text-faint">{n.meta}</p>
      {n.type === "endpoint" && doubtOf(n) && <p className="mt-2"><Sure certainty="inferred" provenance={say("architecture-page.the-address", doubtOf(n))} /></p>}
      {describe(n) && <p className="mt-2 text-[0.8125rem] text-muted">{describe(n)}</p>}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {n.path && <Button size="sm" onClick={() => router.push(codeHref(repo, n.path!, n.line, n.end))}>{say("architecture-page.open-code")}<ArrowUpRight className="size-3" /></Button>}
        {hidden.length > 0 && <Button size="sm" data-testid="arch-neighbours" onClick={() => reveal(hidden)}>{rich("architecture-page.draw", plural(new Set(hidden).size, "hidden neighbour"))}</Button>}
        {n.symbol_id && <><Button size="sm" onClick={() => go("flow", n.symbol_id!)}>{say("architecture-page.follow-execution")}</Button><Button size="sm" onClick={() => go("impact", n.symbol_id!)}>{say("architecture-page.change-impact")}</Button><Button size="sm" onClick={() => go("calls", n.symbol_id!)}>{say("architecture-page.calls-around-it")}</Button></>}
      </div>
      {links(say("architecture-page.relies-on"), out, "target")}{links(say("architecture-page.used-by"), into, "source")}
    </aside>
  );
}

/** A list to choose from beside what was chosen. The list can be put away, and stays away until it is asked for again. */
const SIDE = "rc-side-list";
function Split({ title, side, children }: { title: string; side: React.ReactNode; children: React.ReactNode }) {
  const [open, setOpen] = useState(() => local.get(SIDE) !== "closed");
  const show = (on: boolean) => { local.set(SIDE, on ? "open" : "closed"); setOpen(on); };
  return (
    <div className="flex min-h-0 flex-1 max-md:flex-col max-md:overflow-y-auto">
      <div data-testid="side-list" className={cx("relative shrink-0 border-line px-3 py-3 max-md:border-b md:w-72 md:overflow-y-auto md:border-r xl:w-80", !open && "md:hidden")}>
        <div className="mb-2 flex items-center justify-between gap-2 pl-2"><h2 className="font-semibold">{title}</h2><IconButton label={say("architecture-page.hide-the-list")} className="max-md:hidden" onClick={() => show(false)}><PanelLeftClose className="size-4" /></IconButton></div>
        {side}
      </div>
      <div className="relative min-w-0 flex-1 bg-bg p-5 md:overflow-y-auto md:px-8 md:py-6">
        {!open && <Button size="sm" className="mb-4 max-md:hidden" onClick={() => show(true)}><PanelLeftOpen className="size-3.5" />{say("architecture-page.show-the-list")}</Button>}
        <div className="max-w-2xl">{children}</div>
      </div>
    </div>
  );
}

/** Says what it is for only once it is chosen. */
const Choice = ({ on, onClick, testid, title, text }: { on: boolean; onClick: () => void; testid: string; title: string; text: string }) => <button type="button" data-testid={testid} aria-current={on || undefined} onClick={onClick} title={on ? undefined : text} className={cx("block w-full rounded-md px-2 py-1.5 text-left transition-colors", on ? "selected" : "hover:bg-hover")}><span className="block text-[0.8125rem] font-medium">{title}</span>{on && <span className="block text-xs text-muted">{text}</span>}</button>;

function FlowView({ repo, symbol, show, go }: { repo: string; symbol: number; show: string; go: Go }) {
  const main = useRepoData<Catalogue>(repo, "catalogue", { limit: 8 }), whole = !symbol && (show === "start" || show === "outside");
  const id = whole ? 0 : symbol || mainFlow(main.data?.flows ?? [])?.symbol.id || 0, router = useRouter();
  const flow = useRepoData<Flow>(repo, `flow/${id}`, undefined, { enabled: id > 0, keep: true });
  const side = <><div className="mb-3 grid gap-0.5"><Choice on={whole && show === "start"} testid="flow-show-start" title={say("architecture-page.how-it-starts")} text={say("architecture-page.from-the-command-or-file-that")} onClick={() => go("flow", 0, { show: "start" })} /><Choice on={whole && show === "outside"} testid="flow-show-outside" title={say("architecture-page.values-from-outside")} text={say("architecture-page.where-requests-forms-and-settings-end")} onClick={() => go("flow", 0, { show: "outside" })} /></div>
    <SymbolSearch repo={repo} onPick={(s) => go("flow", s)} /><div className="mt-4 max-md:max-h-64 max-md:overflow-y-auto"><FlowList repo={repo} narrow title={say("architecture-page.what-the-program-does")} current={id} onPick={(f) => (f.symbol.id ? go("flow", f.symbol.id) : router.push(codeHref(repo, f.path, f.line)))} /></div></>;
  const begin = say("architecture-page.where-to-begin");
  if (whole) return <Split title={begin} side={side}>{show === "start" ? <><h2 className="mb-2 text-base font-semibold">{say("architecture-page.how-this-program-starts")}</h2><Legend className="mb-4" /><Lifecycle repo={repo} quiet /></> : <><h2 className="mb-2 text-base font-semibold">{say("architecture-page.where-values-from-outside-end-up")}</h2><Legend className="mb-4" /><ReachView repo={repo} quiet /></>}</Split>;
  return <Split title={begin} side={side}>{!id && main.isError ? <ErrorState title={say("architecture-page.the-starting-points-could-not-be")} error={main.error} onRetry={() => void main.refetch()} /> : !id ? <Empty title={main.isPending ? say("architecture-page.looking-for-starting-points") : say("architecture-page.no-starting-point-was-recognised")}>{say("architecture-page.search-for-any-function-to-follow")}</Empty> : flow.isError ? (isMissing(flow.error) ? <Gone /> : <ErrorState error={flow.error} onRetry={() => void flow.refetch()} />) : !flow.data ? <SkeletonText lines={8} /> : <><h2 className="mb-2 text-base font-semibold break-words">{rich("architecture-page.what-happens-in", flow.data.root.symbol.name)}</h2><FlowTree key={id} flow={flow.data} /></>}</Split>;
}

function ImpactPage({ repo, symbol, path, pasted, go }: { repo: string; symbol: number; path: string; pasted: boolean; go: Go }) {
  const router = useRouter(), one = useRepoData<Impact>(repo, `impact/${symbol}`, undefined, { enabled: symbol > 0, keep: true }), whole = useRepoData<PathImpact>(repo, "impact", { path }, { enabled: !!path });
  const busiest = useRepoData<Architecture>(repo, "architecture", { view: "calls" }), info = useRepo(repo), folders = info.data?.overview.modules ?? [];
  const uses = new Map<string, number>(); for (const e of busiest.data?.edges ?? []) uses.set(e.target, (uses.get(e.target) ?? 0) + 1);
  const top = [...(busiest.data?.nodes ?? [])].filter((n) => uses.has(n.id)).sort((a, b) => uses.get(b.id)! - uses.get(a.id)!).slice(0, 10);
  const row = (key: string, on: boolean, label: string, aside: string, run: () => void) => <button key={key} type="button" aria-current={on || undefined} onClick={run} className={cx("flex w-full justify-between gap-2 rounded-md px-2.5 py-1.5 text-left transition-colors text-[0.8125rem]", on ? "selected" : "hover:bg-hover")}><span className="truncate">{label}</span><span className="shrink-0 text-xs text-faint">{aside}</span></button>;
  const title = say("architecture-page.what-would-you-change");
  const side = <><div className="mb-3"><Choice on={pasted} testid="impact-show-pasted" title={say("architecture-page.a-change-that-is-not-in")} text={say("architecture-page.a-pull-request-or-the-output")} onClick={() => go("impact", 0, { show: "pasted" })} /></div><SymbolSearch repo={repo} onPick={(s) => go("impact", s)} />
    <div className="max-md:max-h-56 max-md:overflow-y-auto">{top.length > 0 && <div className="mt-4"><h3 className="mb-1 text-xs text-faint">{say("architecture-page.used-most")}</h3>{top.map((n) => row(n.id, n.symbol_id === symbol, n.label, plural(uses.get(n.id)!, "caller"), () => go("impact", n.symbol_id!)))}</div>}
    {folders.length > 0 && <div className="mt-4"><h3 className="mb-1 text-xs text-faint">{say("architecture-page.or-a-whole-folder")}</h3>{folders.filter((m) => m.path).slice(0, 10).map((m) => row(m.path, m.path === path, m.name, plural(m.files, "file"), () => go("impact", 0, { path: m.path })))}</div>}</div></>;
  if (pasted) return <Split title={title} side={side}><Pasted repo={repo} /></Split>;
  const q = path ? whole : one, d = q.data;
  return <Split title={title} side={side}>{!symbol && !path ? <Empty title={say("architecture-page.choose-a-function-a-type-or")}>{say("architecture-page.you-will-see-what-relies-on")}{top.length > 0 && <span className="mt-4 flex flex-wrap items-center justify-center gap-2"><span className="text-xs">{say("architecture-page.try-one-that-is-used-often")}</span>{top.slice(0, 3).map((n) => <Button key={n.id} size="sm" onClick={() => go("impact", n.symbol_id!)}>{n.label}</Button>)}</span>}</Empty> : q.isError ? (isMissing(q.error) ? <Gone /> : <ErrorState error={q.error} onRetry={() => void q.refetch()} />) : !d ? <SkeletonText lines={8} /> : "symbol" in d ? (
    <><div className="mb-4 flex flex-wrap items-center justify-between gap-2"><div className="min-w-0"><h2 className="text-base font-semibold break-all" {...symbolProps(d.symbol)}>{rich("architecture-page.if-you-change", d.symbol.name)}</h2><p className="text-xs text-faint">{rich("architecture-page.in", d.symbol.kind, d.symbol.path)}</p></div><span className="flex gap-1.5"><ButtonLink size="sm" data-testid="impact-on-map" href={repoHref("architecture", repo, { view: "map", mark: `impact:${d.symbol.id}` })}>{say("architecture-page.show-on-the-map")}</ButtonLink><Button size="sm" onClick={() => router.push(codeHref(repo, d.symbol.path, d.symbol.start, d.symbol.end))}>{say("architecture-page.open-code")}</Button></span></div>
      <ImpactView key={d.symbol.id} impact={d} name={d.symbol.name} /><Across repo={repo} symbol={symbol} /></>
  ) : (
    <><div className="mb-4"><ButtonLink size="sm" className="float-right" data-testid="impact-on-map" href={repoHref("architecture", repo, { view: "map", mark: `impact:${d.path}` })}>{say("architecture-page.show-on-the-map")}</ButtonLink><h2 className="text-base font-semibold break-all">{rich("architecture-page.if-you-change-something-in", baseName(d.path))}</h2><p className="text-xs break-all text-faint">{d.kind === "folder" ? say("architecture-page.folder", d.path, plural(d.files_inside, "file")) : d.path}</p></div><ImpactView key={d.path} impact={d} name={baseName(d.path)} /><Across repo={repo} path={path} /></>
  )}</Split>;
}
const Gone = () => <Empty title={say("architecture-page.that-symbol-is-not-in-this")}>{say("architecture-page.the-repository-was-indexed-again-since")}</Empty>;

function SymbolSearch({ repo, onPick }: { repo: string; onPick: (id: number) => void }) {
  const [text, setText] = useState(""), q = useDebounced(text.trim(), 180), r = useRepoData<SearchResult>(repo, "search", { q, mode: "symbols" }, { enabled: q.length > 1, keep: true });
  const list: SymbolRef[] = text.trim().length > 1 ? (r.data?.symbols ?? []).slice(0, 8) : [];
  return (
    <div><SearchInput aria-label={say("architecture-page.find-a-function-or-type")} data-testid="symbol-search" placeholder={say("architecture-page.find-a-function-or-type")} value={text} onChange={(e) => setText(e.target.value)} />
      {text.trim().length > 1 && !list.length && <p role="status" className="mt-1.5 text-xs text-muted">{r.isError ? <>{rich("architecture-page.the-search-did-not-answer", <button type="button" className="rounded-sm text-text underline underline-offset-3" onClick={() => void r.refetch()}>{say("architecture-page.try-again")}</button>)}</> : q !== text.trim() || r.isFetching ? say("architecture-page.searching") : say("architecture-page.no-function-or-type-is-called", text.trim())}</p>}
      {list.length > 0 && <ul className="mt-1.5 rounded-lg bg-raised p-1 shadow-pop">{list.map((s) => <li key={s.id}><button type="button" onClick={() => { onPick(s.id); setText(""); }} className="w-full rounded-sm px-2 py-1 text-left hover:bg-hover"><span className="block truncate text-[0.8125rem]">{s.name}</span><span className="block truncate text-2xs text-faint">{rich("architecture-page.in", s.kind, s.path)}</span></button></li>)}</ul>}
    </div>
  );
}

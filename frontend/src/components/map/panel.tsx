"use client";
import { rich, say } from "@/lib/say";
import { ArrowDownLeft, ArrowRight, ArrowUpRight, ChevronDown, ChevronRight, X, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button, ErrorState, IconButton, SkeletonText, Sure } from "@/components/ui/basic";
import { FamilyIcon } from "@/components/graph/cable";
import { LayerTile } from "@/components/ui/glyph";
import { symbolProps } from "@/components/ui/symbol-menu";
import { More, Place } from "@/components/workspace/shared";
import { cx } from "@/lib/cx";
import { countKinds, KINDS, num, plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import { edgeId } from "@/lib/map";
import { familyOf, strandsOf, wordsOf } from "@/lib/relations";
import type { Connection, MapData, MapEdge, MapNode } from "@/lib/types";
import { openCode } from "@/lib/workspace";
import { metaOf, refOf } from "./canvas";

const KIND: Record<MapNode["kind"], string> = { package: "Package", folder: "Folder", group: say("panel.group-of-files"), file: "File", symbol: say("panel.function-or-type"), outside: say("panel.outside-this-part") };
const TESTED: Record<string, string> = { direct: say("panel.tests-call-it-directly"), indirect: say("panel.tests-reach-it-through-other-code"), "none found": say("panel.no-test-was-found-that-reaches") };

/** What a link is made of, each kind with its sign and in words. */
export const Strands = ({ kinds }: { kinds: Record<string, number> }) => <span className="flex flex-wrap gap-x-2.5 gap-y-0.5 text-2xs text-muted">{strandsOf(kinds).map((s) => <span key={s.family} className="inline-flex items-center gap-1"><FamilyIcon family={s.family} className="size-3 shrink-0" />{wordsOf(s.family, s.count)}</span>)}</span>;

export function Side({ title, note, close, children, testid, symbol, tile }: { tile?: ReactNode; title: ReactNode; note?: ReactNode; close: () => void; children: ReactNode; testid: string; symbol?: Parameters<typeof symbolProps>[0] }) {
  return (
    <aside data-testid={testid} className="shrink-0 overflow-y-auto border border-line bg-panel shadow-sheet p-5 max-lg:h-[42%] md:rounded-xl lg:w-72 xl:w-[22rem]">
      <div className="flex items-start gap-3">{tile}<div className="min-w-0 flex-1"><h2 className="text-base leading-snug font-semibold tracking-[-0.01em] break-all" {...symbolProps(symbol)}>{title}</h2>{note && <p className="mt-0.5 text-xs break-all text-faint">{note}</p>}</div><IconButton label={say("panel.close")} className="-mt-0.5 -mr-1" onClick={close}><X className="size-4" /></IconButton></div>
      {children}
    </aside>
  );
}

const Proven = ({ e }: { e: MapEdge }) => <Sure certainty={e.certainty} provenance={e.weight === 1 ? undefined : say("panel.of-links-are-proven-in-the", num(e.verified), num(e.weight))} />;

export function LinkFacts({ e }: { e: MapEdge }) {
  return (
    <div data-testid="map-evidence">
      <p className="text-xs text-muted">{countKinds(e.kinds)}. {e.weight > 1 && say("panel.of-verified", num(e.verified), num(e.weight))}{e.cycle && say("panel.part-of-a-circle-the-two")}</p>
      <div className="mt-1.5"><More items={e.evidence} first={5}>{(x, i) => <Place key={i} path={x.path} start={x.line} end={x.line} title={<code className="line-clamp-2 text-xs font-normal break-all">{x.text || where(x.path, x.line)}</code>} icon={<FamilyIcon family={familyOf(x.kind)} className="mt-0.5 size-3.5 shrink-0" />} note={`${KINDS[x.kind] ?? x.kind} at ${where(x.path, x.line)}`} />}</More></div>
      {e.weight > e.evidence.length && e.evidence.length > 0 && <p className="mt-1 text-xs text-faint">{rich("panel.of-are-listed-as-evidence", num(e.evidence.length), num(e.weight))}</p>}
    </div>
  );
}

function LinkRow({ e, other, choose }: { e: MapEdge; other: MapNode | undefined; choose: (key: string) => void }) {
  const [on, setOn] = useState(false), Icon = on ? ChevronDown : ChevronRight;
  if (!other) return null;
  return (
    <li>
      <div className="flex items-center gap-1"><button type="button" aria-expanded={on} aria-label={say("panel.the-lines-behind-the-link-to", on ? "Hide" : "Show", other.label)} onClick={() => setOn(!on)} className="rounded-sm p-1 text-faint hover:bg-hover hover:text-text"><Icon className="size-3" /></button>
        <button type="button" onClick={() => choose(other.key)} className="min-w-0 flex-1 rounded-md px-1 py-1 text-left hover:bg-hover"><span className="block truncate text-[0.8125rem] font-medium">{other.label}</span><Strands kinds={e.kinds} /></button><Proven e={e} /></div>
      {on && <div className="pt-1 pb-2 pl-6"><LinkFacts e={e} /></div>}
    </li>
  );
}

export function NodePanel({ d, n, close, choose, toggle, into, impact, calls, connect, compare, mark }: { compare: () => void; d: MapData; n: MapNode; close: () => void; choose: (key: string) => void; toggle: () => void; into: () => void; impact: () => void; calls: () => void; connect: () => void; mark?: string }) {
  const by = new Map(d.nodes.map((x) => [x.key, x])), sort = (l: MapEdge[]) => [...l].sort((a, b) => b.weight - a.weight), out = sort(d.edges.filter((e) => e.source === n.key)), into_ = sort(d.edges.filter((e) => e.target === n.key)), can = n.children > 0 && n.kind !== "outside";
  const links = (title: string, Icon: LucideIcon, list: MapEdge[], other: "source" | "target") => list.length > 0 && <div className="mt-5"><h3 className="mb-1.5 flex items-center gap-2 border-t border-line pt-4 text-[0.8125rem] font-semibold"><Icon aria-hidden className="size-4 text-faint" />{title}<span className="font-normal text-faint tabular-nums">{num(list.length)}</span></h3><More as="ol" items={list} first={8}>{(e) => <LinkRow key={edgeId(e)} e={e} other={by.get(e[other])} choose={choose} />}</More></div>;
  return (
    <Side testid="arch-detail" tile={<LayerTile layer={n.kind === "outside" ? "External" : n.layer} path={n.kind === "file" ? n.path : undefined} kind={n.kind} className="size-10" />} title={n.label} symbol={refOf(n)} close={close} note={n.kind === "outside" ? metaOf(n) : `${KIND[n.kind]}, ${metaOf(n)}${n.path && n.path !== n.label ? ` · ${n.path}` : ""}`}>
      {(mark || n.reason) && <p className="mt-2 text-[0.8125rem] text-muted">{mark && <span className="text-text">{mark} </span>}{n.reason}</p>}
      <ul className="mt-2 grid gap-0.5 text-[0.8125rem] text-muted">{n.layer && !["Other", "External"].includes(n.layer) && !["symbol", "file"].includes(n.kind) && <li>{rich("panel.layer", n.layer)}</li>}{TESTED[n.tested] && <li>{TESTED[n.tested]}</li>}{n.cycle && <li>{say("panel.it-is-part-of-a-circle")}</li>}</ul>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {can && <Button size="sm" onClick={toggle} data-testid="map-toggle">{n.open ? say("panel.close-it") : say("panel.open-it-here")}</Button>}
        {can && ["folder", "package", "group"].includes(n.kind) && <Button size="sm" onClick={into} data-testid="map-into">{say("panel.look-only-at-this")}</Button>}
        {(n.kind === "file" || n.kind === "symbol") && <Button size="sm" onClick={() => openCode(n.path, n.kind === "symbol" ? n.line : 0)}>{say("panel.read-the-code")}</Button>}
        {(n.kind === "symbol" ? !!n.symbol_id : ["file", "folder", "package"].includes(n.kind) && !!n.path) && <Button size="sm" onClick={impact}>{say("panel.change-impact")}</Button>}
        {n.kind === "symbol" && !!n.symbol_id && <Button size="sm" onClick={calls}>{say("panel.calls-around-it")}</Button>}
        {!n.key.startsWith("outside:") && <Button size="sm" onClick={connect} data-testid="map-connect">{say("panel.how-is-it-connected-to")}</Button>}
        {["folder", "package", "file", "group"].includes(n.kind) && <Button size="sm" onClick={compare} data-testid="map-compare">{say("panel.compare-with")}</Button>}
      </div>
      {links("Uses", ArrowUpRight, out, "target")}{links(say("panel.used-by"), ArrowDownLeft, into_, "source")}
      {!out.length && !into_.length && <p className="mt-5 text-[0.8125rem] text-muted">{n.open ? say("panel.its-links-are-drawn-at-the") : say("panel.no-link-to-the-other-parts")}</p>}
    </Side>
  );
}

export function EdgePanel({ d, e, close, choose }: { d: MapData; e: MapEdge; close: () => void; choose: (key: string) => void }) {
  const name = (k: string) => d.nodes.find((n) => n.key === k)?.label ?? k, end = (k: string) => <button type="button" onClick={() => choose(k)} className="rounded-sm underline decoration-line-strong underline-offset-3">{name(k)}</button>;
  return <Side testid="map-link" close={close} title={<>{end(e.source)} <span className="font-normal text-muted">{say("panel.relies-on")}</span> {end(e.target)}</>}><p className="my-2.5 flex flex-wrap items-center gap-x-3 gap-y-1"><Strands kinds={e.kinds} /><Proven e={e} /></p><LinkFacts e={e} />{e.implied && <p className="mt-3 text-xs text-muted">{say("panel.this-link-is-already-explained-by")}</p>}</Side>;
}

/** How one part reaches another, step by step, each with its line. */
export function WayPanel({ repo, from, to, names, close, swap, choose }: { repo: string; from: string; to: string; names: (key: string) => string; close: () => void; swap: () => void; choose: (key: string) => void }) {
  const q = useRepoData<Connection>(repo, "connection", { from, to }), d = q.data;
  return (
    <Side testid="map-connection" close={close} title={<>{names(from)} <ArrowRight className="inline size-4 text-faint" aria-label={say("panel.to")} /> {names(to)}</>}>
      <Button size="sm" className="mt-3" onClick={swap}>{say("panel.look-the-other-way-round")}</Button>
      <div className="mt-4">{q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !d ? <SkeletonText lines={5} /> : !d.found ? <><p className="font-medium">{say("panel.no-way-was-found-in-this")}</p><p className="mt-1 text-xs break-words text-muted">{d.searched}</p></> : d.paths.map((p, i) => (
        <section key={i} className={cx("mb-5", i > 0 && "border-t border-line pt-4")}>
          <h3 className="mb-1 flex items-center justify-between text-xs text-muted"><span>{i === 0 ? say("panel.shortest-way") : say("panel.another-way")}, {plural(p.steps.length, "step")}</span><Sure certainty={p.certainty} /></h3>
          <ol>{p.steps.map((s, k) => (
            <li key={k} className={cx("border-l pl-3", s.certainty === "verified" ? "border-line-strong" : "border-dashed border-line-strong")}>
              {k === 0 && <button type="button" onClick={() => choose(s.from.key)} className="-ml-1 rounded-sm px-1 text-[0.8125rem] font-medium hover:bg-hover">{s.from.label}</button>}
              <Place path={s.path} start={s.line} end={s.line} title={<span className="text-xs font-normal text-muted">{KINDS[s.kind] ?? s.kind}</span>} icon={<FamilyIcon family={familyOf(s.kind)} className="mt-0.5 size-3.5 shrink-0" />} note={where(s.path, s.line)} aside={<Sure certainty={s.certainty} />} />
              <button type="button" onClick={() => choose(s.to.key)} className="-ml-1 rounded-sm px-1 text-[0.8125rem] font-medium hover:bg-hover">{s.to.label}</button>
            </li>
          ))}</ol>
        </section>
      ))}</div>
    </Side>
  );
}

/** The same boxes as an indented list: for small screens, and for everyone who does not use a drawing. */
export function MapList({ d, chosen, onChoose, onToggle, marks }: { d: MapData; chosen: string | null; onChoose: (key: string) => void; onToggle: (n: MapNode) => void; marks: Map<string, { count: number }> | null }) {
  const kids = new Map<string, MapNode[]>(), known = new Set(d.nodes.map((n) => n.key));
  for (const n of d.nodes) { const p = known.has(n.parent) ? n.parent : ""; kids.set(p, [...(kids.get(p) ?? []), n]); }
  const rows = (parent: string, depth: number): ReactNode[] => (kids.get(parent) ?? []).flatMap((n) => {
    const can = n.children > 0 && n.kind !== "outside", Icon = n.open ? ChevronDown : ChevronRight, uses = d.edges.filter((e) => e.source === n.key).length, used = d.edges.filter((e) => e.target === n.key).length;
    return [<li key={n.key} className={cx("flex items-start border-b border-line last:border-0", chosen === n.key && "bg-marker-wash")} style={{ paddingLeft: Math.min(depth, 6) * 14 }}>
      {can ? <button type="button" aria-expanded={n.open} aria-label={`${n.open ? "Close" : "Open"} ${n.label}`} onClick={() => onToggle(n)} className="mt-1.5 rounded-sm p-2 text-faint hover:text-text"><Icon className="size-4" /></button> : <span className="w-8 shrink-0" />}
      <button type="button" data-testid="map-row" data-key={n.key} aria-current={chosen === n.key || undefined} {...symbolProps(refOf(n))} onClick={() => onChoose(n.key)} className="flex min-w-0 flex-1 items-start gap-2.5 rounded-sm py-2.5 pr-3 text-left transition-colors hover:bg-hover/70"><LayerTile layer={n.kind === "outside" ? "External" : n.layer} path={n.kind === "file" ? n.path : undefined} kind={n.kind} /><span className="min-w-0"><span className="font-medium break-all">{n.label}</span>{marks?.has(n.key) && <span className="ml-2 rounded-sm bg-marker-wash px-1 text-2xs">{marks.get(n.key)!.count}</span>}<span className="block text-xs text-faint">{metaOf(n)}{uses > 0 && say("panel.uses", uses, uses === 1 ? "part" : "parts")}{used > 0 && say("panel.used-by-2", used)}</span></span></button></li>, ...rows(n.key, depth + 1)];
  });
  return <div data-testid="map-list" className="absolute inset-0 overflow-y-auto p-4"><ul className="sheet mx-auto max-w-3xl">{rows("", 0)}</ul></div>;
}

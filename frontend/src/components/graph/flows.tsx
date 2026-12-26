"use client";
import { rich, say } from "@/lib/say";
import { Globe, MousePointerClick, Power, SquareFunction, SquareTerminal, Zap, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { ErrorState, pill, SkeletonText, Sure } from "@/components/ui/basic";
import { LayerTile } from "@/components/ui/glyph";
import { Address, doubtOf } from "@/components/workspace/shared";
import { symbolProps } from "@/components/ui/symbol-menu";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { titleOf } from "@/lib/discover";
import { num, plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Catalogue, ProgramFlow } from "@/lib/types";
import { openCode, useWork } from "@/lib/workspace";

const KIND: Record<ProgramFlow["kind"], [string, string]> = { start: ["Start", say("flows.program-starts")], action: [say("flows.user-action"), say("flows.user-actions")], endpoint: [say("flows.web-address"), say("flows.web-addresses")], event: ["Event", say("flows.events-and-tasks")], command: ["Command", "Commands"], function: ["Function", say("flows.main-functions")] };

const SIGN: Record<ProgramFlow["kind"], [LucideIcon, string]> = { start: [Power, "Infrastructure"], action: [MousePointerClick, "Interface"], endpoint: [Globe, "API"], event: [Zap, "API"], command: [SquareTerminal, "Infrastructure"], function: [SquareFunction, "Logic"] };

/** What the program does, as the flows that run through it, best first. */
export function FlowList({ repo, onPick, current, first = 12, narrow }: { repo: string; onPick?: (f: ProgramFlow) => void; current?: number; first?: number; /** In a side panel: names only. */ narrow?: boolean }) {
  const [kind, setKind] = useState(""), [limit, setLimit] = useState(first), q = useRepoData<Catalogue>(repo, "catalogue", { limit, ...(kind ? { kind } : {}) }, { keep: true }), d = q.data;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText lines={6} />;
  const kinds = Object.entries(d.kinds).filter(([, n]) => n > 0) as [ProgramFlow["kind"], number][];
  if (!d.flows.length && !kind) return <p className="text-[0.8125rem] text-muted">{say("flows.no-user-action-web-address-or")}</p>;
  const open = onPick ?? ((f: ProgramFlow) => { useWork.setState({ flowPart: "calls", right: "flow" }); openCode(f.path, f.symbol.start ?? f.line, f.symbol.end); });
  return (
    <div data-testid="flows" aria-busy={q.isPlaceholderData}>
      {kinds.length > 1 && <div role="radiogroup" aria-label={say("flows.kind")} onKeyDown={arrows()} className="mb-3 flex flex-wrap gap-1">{([["", Object.values(d.kinds).reduce((a, b) => a + b, 0)], ...kinds] as [string, number][]).map(([k, n]) => <button key={k} type="button" role="radio" aria-checked={kind === k} tabIndex={kind === k ? 0 : -1} onClick={() => { setKind(k); setLimit(first); }} className={pill(kind === k)}>{k ? KIND[k as ProgramFlow["kind"]][1] : say("flows.all")} <span className="text-faint tabular-nums">{num(n)}</span></button>)}</div>}
      <ol className={cx(narrow ? "grid gap-0.5" : "sheet divide-y divide-line")}>{d.flows.map((f) => {
        const { name, rest } = titleOf(f), on = current !== undefined && f.symbol.id === current, doubt = doubtOf(f);
        return (
          <li key={f.id}><button type="button" data-testid="flow-item" data-kind={f.kind} aria-current={on || undefined} {...symbolProps(f.symbol)} onClick={() => open(f)} title={`${f.path}:${f.line}`} className={cx("flex w-full text-left transition-colors duration-150", narrow ? "items-start gap-2.5 rounded-md px-2 py-1.5" : "items-center gap-3.5 px-4 py-2.75", on ? "bracketed" : narrow ? "hover:bg-hover" : "-outline-offset-2 hover:bg-hover/70")}>
            <LayerTile icon={SIGN[f.kind]?.[0]} layer={SIGN[f.kind]?.[1] ?? ""} method={f.addresses[0]?.method} className={narrow ? "mt-px size-7 rounded-md [&_svg]:size-3.5" : undefined} />
            <span className="min-w-0 flex-1"><span className={cx("block break-words", narrow ? "text-[0.8125rem]" : "font-medium")}>{name}</span><span className="block text-xs break-all text-muted">{f.addresses.length ? f.addresses.slice(0, 2).map((a, i) => <span key={i}>{i > 0 && ", "}<Address method={a.method} path={a.path} doubt={doubt} /></span>) : rest || where(f.path, f.line)}</span></span>
            {!narrow && <span className="shrink-0 text-xs text-faint max-sm:hidden">{KIND[f.kind]?.[0]}, {plural(f.length + f.more, "step")}</span>}
          </button></li>
        );
      })}</ol>
      {d.total > d.flows.length && <button type="button" onClick={() => setLimit((n) => Math.min(100, n + 20))} disabled={limit >= 100} className="mt-2.5 rounded-sm text-xs font-medium text-muted underline-offset-3 enabled:hover:text-text enabled:hover:underline">{limit >= 100 ? say("flows.the-first-of-are-listed", num(d.flows.length), num(d.total)) : say("flows.show-more", num(Math.min(20, d.total - d.flows.length)))}</button>}
    </div>
  );
}

/** “Step 5 of 15 in: Place an order”, for the function that is looked at. */
export function PartOf({ repo, symbol }: { repo: string; symbol: number }) {
  const q = useRepoData<Catalogue>(repo, "catalogue", { symbol_id: symbol, limit: 20 }), d = q.data, [all, setAll] = useState(false);
  const list = (d?.flows ?? []).filter((f) => f.at?.length && f.symbol.id !== symbol);
  if (q.isError && !d) return <p role="alert" className="text-[0.8125rem] text-muted">{rich("flows.the-flows-that-pass-through-here", <button type="button" onClick={() => void q.refetch()} className="rounded-sm text-text underline underline-offset-3">{say("flows.try-again")}</button>)}</p>;
  if (!list.length) return null;
  return (
    <div data-testid="part-of" className="text-[0.8125rem]">
      <ul className="grid gap-0.5">{(all ? list : list.slice(0, 3)).map((f) => <li key={f.id} className="flex items-baseline gap-2"><button type="button" onClick={() => { useWork.setState({ flowPart: "calls", right: "flow" }); openCode(f.path, f.symbol.start ?? f.line, f.symbol.end); }} className="-mx-1.5 min-w-0 flex-1 rounded-md px-1.5 py-1 text-left hover:bg-hover"><span className="text-muted">{rich("flows.step-of-in", f.at!.slice(0, 2).join(" and "), f.length + f.more)}</span><span className="font-medium">{titleOf(f).name}</span></button>{f.certainty === "inferred" && <Sure certainty="inferred" />}</li>)}</ul>
      {list.length > 3 && !all && <button type="button" onClick={() => setAll(true)} className="mt-0.5 rounded-sm text-xs text-muted hover:text-text">{rich("flows.show-more-flows", list.length - 3)}</button>}
    </div>
  );
}

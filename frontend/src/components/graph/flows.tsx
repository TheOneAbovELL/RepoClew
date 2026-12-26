"use client";
import { rich, say } from "@/lib/say";
import { Check, ChevronDown, Globe, MousePointerClick, Power, SquareFunction, SquareTerminal, Zap, type LucideIcon } from "lucide-react";
import { DropdownMenu as M } from "radix-ui";
import { useState } from "react";
import { Button, ErrorState, SkeletonText, Sure } from "@/components/ui/basic";
import { LayerTile } from "@/components/ui/glyph";
import { menuRow, menuSurface } from "@/components/ui/overlay";
import { Address, doubtOf } from "@/components/workspace/shared";
import { symbolProps } from "@/components/ui/symbol-menu";
import { cx } from "@/lib/cx";
import { titleOf } from "@/lib/discover";
import { num, plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Catalogue, ProgramFlow } from "@/lib/types";
import { openCode, useWork } from "@/lib/workspace";

const KIND: Record<ProgramFlow["kind"], [string, string]> = { start: ["Start", say("flows.program-starts")], action: [say("flows.user-action"), say("flows.user-actions")], endpoint: [say("flows.web-address"), say("flows.web-addresses")], event: ["Event", say("flows.events-and-tasks")], command: ["Command", "Commands"], function: ["Function", say("flows.main-functions")] };

const SIGN: Record<ProgramFlow["kind"], [LucideIcon, string]> = { start: [Power, "Infrastructure"], action: [MousePointerClick, "Interface"], endpoint: [Globe, "API"], event: [Zap, "API"], command: [SquareTerminal, "Infrastructure"], function: [SquareFunction, "Logic"] };

/** The kind of flow that is listed, chosen in one menu. */
function KindMenu({ counts, value, onChange }: { counts: [string, number][]; value: string; onChange: (kind: string) => void }) {
  const name = (k: string) => (k ? KIND[k as ProgramFlow["kind"]][1] : say("flows.all"));
  return (
    <M.Root>
      <M.Trigger asChild><Button size="sm" variant="ghost" data-testid="flow-filter">{say("flows.show-kind", name(value))}<ChevronDown aria-hidden className="size-3.5" /></Button></M.Trigger>
      <M.Portal>
        <M.Content align="end" sideOffset={4} collisionPadding={8} className={menuSurface}>
          <M.RadioGroup value={value} onValueChange={onChange}>
            {counts.map(([k, n]) => <M.RadioItem key={k} value={k} className={menuRow()}><Check className={cx(value !== k && "invisible")} /><span className="flex-1">{name(k)}</span><span className="text-muted tabular-nums">{num(n)}</span></M.RadioItem>)}
          </M.RadioGroup>
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

/** What the program does, as the flows that run through it, best first. */
export function FlowList({ repo, onPick, current, first = 8, narrow, title }: { repo: string; onPick?: (f: ProgramFlow) => void; current?: number; first?: number; /** In a side panel: names only. */ narrow?: boolean; /** Stands beside the menu of kinds. */ title?: string }) {
  const [kind, setKind] = useState(""), [limit, setLimit] = useState(first), q = useRepoData<Catalogue>(repo, "catalogue", { limit, ...(kind ? { kind } : {}) }, { keep: true }), d = q.data;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText lines={6} />;
  const kinds = Object.entries(d.kinds).filter(([, n]) => n > 0) as [ProgramFlow["kind"], number][];
  if (!d.flows.length && !kind) return <p className="text-[0.8125rem] text-muted">{say("flows.no-user-action-web-address-or")}</p>;
  const open = onPick ?? ((f: ProgramFlow) => { useWork.setState({ flowPart: "calls", right: "flow" }); openCode(f.path, f.symbol.start ?? f.line, f.symbol.end); });
  const counts: [string, number][] = [["", Object.values(d.kinds).reduce((a, b) => a + b, 0)], ...kinds];
  return (
    <div data-testid="flows" aria-busy={q.isPlaceholderData}>
      {(title || kinds.length > 1) && <div className="mb-1 flex items-center justify-between gap-2">{title ? <h3 className="text-xs text-muted">{title}</h3> : <span />}{kinds.length > 1 && <KindMenu counts={counts} value={kind} onChange={(k) => { setKind(k); setLimit(first); }} />}</div>}
      <ol className={cx(narrow ? "grid gap-0.5" : "divide-y divide-line border-y border-line")}>{d.flows.map((f) => {
        const { name, rest } = titleOf(f), on = current !== undefined && f.symbol.id === current, doubt = doubtOf(f);
        return (
          <li key={f.id}><button type="button" data-testid="flow-item" data-kind={f.kind} aria-current={on || undefined} {...symbolProps(f.symbol)} onClick={() => open(f)} title={`${narrow ? `${name}\n` : ""}${f.path}:${f.line}`} className={cx("flex w-full items-start text-left transition-colors duration-150", narrow ? "gap-2 rounded-md px-2 py-1.5" : "gap-3 px-2 py-2.5 -outline-offset-2", on ? "selected" : "hover:bg-hover")}>
            <LayerTile plain icon={SIGN[f.kind]?.[0]} layer={SIGN[f.kind]?.[1] ?? ""} method={f.addresses[0]?.method} className={cx("mt-0.5 h-4 [&_svg]:size-3.5", f.addresses[0]?.method ? "w-8 justify-start" : "size-4")} />
            <span className="min-w-0 flex-1"><span className={cx("block", narrow ? "truncate text-[0.8125rem]" : "font-medium break-words")}>{name}</span><span className={cx("block text-xs text-muted", narrow ? "truncate" : "break-all")}>{f.addresses.length ? f.addresses.slice(0, 2).map((a, i) => <span key={i}>{i > 0 && ", "}<Address method={a.method} path={a.path} doubt={doubt} /></span>) : rest || where(f.path, f.line)}</span></span>
            {!narrow && <span className="shrink-0 text-xs text-muted max-sm:hidden">{KIND[f.kind]?.[0]}, {plural(f.length + f.more, "step")}</span>}
          </button></li>
        );
      })}</ol>
      {d.total > d.flows.length && (limit >= 100 ? <p className="mt-2 text-xs text-muted">{say("flows.the-first-of-are-listed", num(d.flows.length), num(d.total))}</p>
        : <Button variant="ghost" size="sm" className="mt-1" onClick={() => setLimit(100)}>{d.total <= 100 ? say("basic.show-all", num(d.total)) : say("flows.show-more", num(100 - d.flows.length))}</Button>)}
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

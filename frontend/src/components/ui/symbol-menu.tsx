"use client";
import { say } from "@/lib/say";
import { Copy, GitBranch, Hammer, ListTree, MessageSquare, Network, ScanText, SquareArrowOutUpRight, Waypoints } from "lucide-react";
import { useRouter } from "next/navigation";
import { DropdownMenu as M } from "radix-ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useRepoId } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import type { SymbolRef } from "@/lib/types";
import { lookUp, openCode, showLinks, showRight, useWork } from "@/lib/workspace";
import { copyText, menuRow, menuSurface } from "./overlay";

type Named = Pick<SymbolRef, "name" | "path" | "start"> & Partial<Pick<SymbolRef, "id" | "end" | "kind">>;
const RUNS = /function|method|constructor|handler|endpoint/, TYPES = /class|struct|interface|trait|enum|record|type|protocol|object/;

/** Marks an element as a name that can be opened, so that a right click, or the menu key, offers the same actions everywhere. */
export const symbolProps = (s: Partial<SymbolRef> | null | undefined): { "data-symbol"?: string } =>
  s?.name && s.path ? { "data-symbol": JSON.stringify({ id: s.id, name: s.name, kind: s.kind, path: s.path, start: s.start ?? 1, end: s.end }) } : {};

/** One menu for every name in the application. It opens where the pointer is, or at the focused element. */
export function SymbolMenu() {
  const [at, setAt] = useState<{ x: number; y: number; s: Named } | null>(null), [open, setOpen] = useState(false);
  const from = useRef<HTMLElement | null>(null), chosen = useRef<(() => void) | null>(null), repo = useRepoId(), router = useRouter();
  useEffect(() => {
    const show = (e: MouseEvent) => {
      const el = (e.target as Element | null)?.closest?.<HTMLElement>("[data-symbol]");
      if (!el) return;
      e.preventDefault();
      const box = el.getBoundingClientRect(), byKey = e.clientX === 0 && e.clientY === 0;
      from.current = el.matches("button, a, [tabindex]") ? el : el.querySelector<HTMLElement>("button, a") ?? el.closest<HTMLElement>("button, a, [tabindex]");
      setAt({ x: byKey ? box.left + 12 : e.clientX, y: byKey ? box.bottom : e.clientY, s: JSON.parse(el.dataset.symbol!) as Named });
      setOpen(true);
    };
    document.addEventListener("contextmenu", show);
    return () => document.removeEventListener("contextmenu", show);
  }, []);
  if (!at || !repo) return null;
  const { s } = at;
  const go = (then?: () => void) => () => {
    openCode(s.path, s.start, s.end ?? s.start);
    then?.();
  };
  const runs = RUNS.test(s.kind ?? ""), acts = runs || TYPES.test(s.kind ?? ""), used = acts || /table|model|entity|constant|variable|field|property/.test(s.kind ?? "") || !s.kind;
  const items: ({ id: string; label: string; icon: ReactNode; run: () => void } | null)[] = [
    { id: "open", label: say("symbol-menu.open"), icon: <SquareArrowOutUpRight />, run: go() },
    { id: "explain", label: say("symbol-menu.explain"), icon: <ScanText />, run: go(() => { useWork.setState({ explainView: "words" }); showRight("explain"); }) },
    ...(acts ? [{ id: "behaviour", label: say("symbol-menu.what-it-does-and-needs"), icon: <Hammer />, run: go(() => { useWork.setState({ explainView: "behaviour" }); showRight("explain"); }) }] : []),
    ...(runs ? [{ id: "flow", label: say("symbol-menu.follow-its-execution"), icon: <Waypoints />, run: go(() => { useWork.setState({ flowPart: "calls" }); showRight("flow"); }) }] : []),
    ...(used ? [{ id: "uses", label: say("symbol-menu.where-it-is-used"), icon: <ListTree />, run: go(() => (s.id ? lookUp({ id: s.id, name: s.name, path: s.path, line: s.start }) : showLinks("uses"))) }, { id: "change", label: say("symbol-menu.what-a-change-would-reach"), icon: <GitBranch />, run: go(() => showLinks("change")) }] : []),
    { id: "ask", label: say("symbol-menu.ask-about-it"), icon: <MessageSquare />, run: go(() => showRight("ask")) },
    null,
    { id: "graph", label: say("symbol-menu.show-it-on-the-map"), icon: <Network />, run: () => router.push(repoHref("architecture", repo, { view: "map", show: s.path })) },
    { id: "copy", label: say("symbol-menu.copy-name"), icon: <Copy />, run: () => void copyText(s.name, say("symbol-menu.name-copied")) },
  ];
  return (
    <M.Root open={open} onOpenChange={setOpen} modal={false}>
      <M.Trigger asChild><span aria-hidden className="pointer-events-none fixed size-0" style={{ left: at.x, top: at.y }} /></M.Trigger>
      <M.Portal>
        <M.Content key={`${at.x},${at.y},${s.name}`} data-testid="symbol-menu" aria-label={say("symbol-menu.actions-for", s.name)} align="start" sideOffset={2} collisionPadding={8} className={menuSurface}
          onCloseAutoFocus={(e) => { e.preventDefault(); const run = chosen.current; chosen.current = null; if (run) setTimeout(run); else from.current?.focus(); }}>
          <M.Label className="max-w-72 truncate px-2 py-1.5 font-mono text-xs text-muted">{s.name}</M.Label>
          {items.map((i, n) => (i ? <M.Item key={i.id} data-testid={`symbol-${i.id}`} onSelect={() => { chosen.current = i.run; }} className={menuRow()}>{i.icon}{i.label}</M.Item> : <M.Separator key={n} className="my-1 h-px bg-line" />))}
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

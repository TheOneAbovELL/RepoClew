"use client";
import { rich, say } from "@/lib/say";
import { useRef, useState, type ReactNode } from "react";
import { Button, SkeletonText, Sure, Tip } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { symbolProps } from "@/components/ui/symbol-menu";
import { cx } from "@/lib/cx";
import { KINDS, where } from "@/lib/format";
import { useFile } from "@/lib/hooks";
import type { Certainty, Citation, Endpoint, Link, SymbolRef } from "@/lib/types";
import { openCode, point, useWork } from "@/lib/workspace";

export function Block({ title, aside, children, testid }: { title: string; aside?: ReactNode; children: ReactNode; testid?: string }) {
  return (
    <section data-testid={testid} className="border-t border-line px-5 py-4.5 first:border-0">
      <div className="mb-2.5 flex items-center justify-between gap-2"><h3 className="text-[0.8125rem] font-semibold">{title}</h3>{aside}</div>
      {children}
    </section>
  );
}

/** Stands in for something about the open file. When that file could not be opened, nothing more will come. */
export function Waiting({ lines, className = "p-4" }: { lines: number; className?: string }) {
  const { repo, path } = useWork(), file = useFile(repo, path);
  if (!path) return <p className={cx("text-[0.8125rem] text-muted", className)}>{say("shared.open-a-file-to-see-this")}</p>;
  if (!file.isError) return <div className={className}><SkeletonText lines={lines} /></div>;
  return <div className={cx("text-[0.8125rem] text-muted", className)}><p>{say("shared.the-file-could-not-be-opened")}</p><Button size="sm" className="mt-3" onClick={() => void file.refetch()}>{say("shared.try-again")}</Button></div>;
}

/** Points at lines in the editor while a list entry is under the pointer or focused. */
export const usePointer = (path: string, start: number, end: number) => {
  const here = useWork((s) => s.path === path);
  if (!here) return {};
  return { onMouseEnter: () => point({ start, end }), onMouseLeave: () => point(null), onFocus: () => point({ start, end }), onBlur: () => point(null) };
};

export function Place({ path, start, end, title, note, text, aside, icon, testid, symbol, below }: { /** The name behind this place, for its menu. */ symbol?: Partial<SymbolRef> | null; /** Shown under the entry, outside its button, so that it can hold buttons of its own. */ below?: ReactNode; path: string; start: number; end: number; title: ReactNode; note?: ReactNode; text?: string; aside?: ReactNode; icon?: ReactNode; testid?: string }) {
  const pointer = usePointer(path, start, end);
  return (
    <div className="flex items-start gap-2">
      <div className="min-w-0 flex-1">
      <button type="button" data-testid={testid} data-path={path} title={start ? `${path}:${start}` : path} {...symbolProps(symbol)} onClick={() => openCode(path, start, end)} {...pointer} className="-mx-1.5 flex w-[calc(100%+0.75rem)] min-w-0 gap-2 rounded-md px-1.5 py-1 text-left hover:bg-hover">
        {icon}
        <span className="min-w-0"><span className="text-[0.8125rem] font-medium break-words">{title}</span>{note && <span className="block truncate text-2xs text-faint">{note}</span>}{text && <span className="block text-xs text-muted"><Inline text={text} /></span>}</span>
      </button>
      {below && <div className="pb-1.5 text-xs text-muted">{below}</div>}
      </div>
      {aside && <span className="shrink-0 pt-1.5">{aside}</span>}
    </div>
  );
}

/** A name in running text that opens its code. */
export function Name({ symbol: s, children }: { symbol: Partial<SymbolRef>; children?: ReactNode }) {
  if (!s.path) return <span className="font-medium">{children ?? s.name}</span>;
  return <button type="button" {...symbolProps(s)} title={`${s.path}:${s.start ?? 1}`} onClick={() => openCode(s.path!, s.start ?? 1, s.end)} className="rounded-sm font-medium break-all text-text underline decoration-line-strong underline-offset-3 hover:decoration-marker-text">{children ?? s.name}</button>;
}

/** Conditions on the way to something, nearest last. The keyword tells what kind each one is. */
export function Only({ when, className }: { when: { text: string; line: number; kind?: string }[]; className?: string }) {
  if (!when.length) return null;
  return (
    <span data-testid="flow-condition" className={cx("block text-xs text-muted", className)}>
      {when.map((w, i) => {
        const inside = w.kind === "exception" || /^(except|catch|rescue|for|while|loop|foreach|with)\b/.test(w.text);
        return <span key={i}>{i > 0 && say("shared.and")}{inside ? say("shared.inside") : w.kind === "case" ? say("shared.in-the-case") : say("shared.only-if")}<code className="ic">{w.text}</code></span>;
      })}
    </span>
  );
}

export function LinkRow({ link: l }: { link: Link }) {
  const s = l.symbol;
  return <Place symbol={s} path={s?.path ?? l.file ?? l.at} start={s?.start ?? 0} end={s?.end ?? 0} title={s?.name ?? (l.file ?? "").split("/").at(-1)} note={`${KINDS[l.kind] ?? l.kind}${l.label && l.kind === "requests" ? ` ${l.label}` : ""} at ${where(l.at, l.line)}`} text={s?.summary ?? l.summary} aside={<Sure certainty={l.certainty} provenance={l.provenance} />} />;
}
export const SymbolRow = ({ symbol: s, aside }: { symbol: SymbolRef; aside?: ReactNode }) => <Place symbol={s} path={s.path} start={s.start} end={s.end} title={s.name} note={`${s.kind} · ${where(s.path, s.start)}`} text={s.summary} aside={aside} />;
export const EndpointRow = ({ endpoint: e }: { endpoint: Endpoint }) => <Place path={e.file} start={e.line} end={e.line} title={<Address method={e.method} path={e.path} doubt={doubtOf(e)} />} note={say("shared.handled-by-at", e.framework, e.handler, where(e.file, e.line))} aside={doubtOf(e) ? <Sure certainty="inferred" provenance={say("shared.the-address", doubtOf(e))} /> : undefined} />;

/** Why an address is not a known one, or an empty string. */
export const doubtOf = (e: { certainty?: Certainty; note?: string }): string => e.note || (e.certainty === "inferred" ? say("shared.worked-out-from-its-parts") : "");
/** A web address. One that is not certain is dashed, as an inferred link is, and says why. */
export function Address({ method, path, doubt }: { method?: string; path: string; doubt: string }) {
  const text = <span data-testid="address" data-certainty={doubt ? "inferred" : "verified"} className={cx("font-mono text-xs break-all", doubt && "border-b border-dashed border-line-strong")}>{method && <span className="font-semibold">{method} </span>}<span className="font-normal">{path}</span></span>;
  return doubt ? <Tip label={<span>{rich("shared.the-address-is-not-certain", <b className="font-semibold">{say("shared.inferred")}</b>, doubt)}</span>}><span>{text}<span className="sr-only">{rich("shared.address-inferred", doubt)}</span></span></Tip> : text;
}

/** A list that shows its beginning, so that one busy function does not bury the rest of the panel. */
export function More<T>({ items, children, first = 6, empty, className = "grid grid-cols-1 gap-0.5", as: Box = "div" }: { /** `ol` when the entries are list items. */ as?: "div" | "ol"; items: T[]; children: (item: T, i: number) => ReactNode; first?: number; empty?: string; className?: string }) {
  const [all, setAll] = useState(false), box = useRef<HTMLDivElement & HTMLOListElement>(null);
  if (!items.length) return empty ? <p className="text-[0.8125rem] text-muted">{empty}</p> : null;
  // The button disappears, so the focus goes on to the first entry that it uncovered.
  const show = () => { setAll(true); requestAnimationFrame(() => box.current?.children[first]?.querySelector<HTMLElement>("button, a")?.focus()); };
  return (
    <>
      <Box ref={box} className={className}>{(all ? items : items.slice(0, first)).map(children)}</Box>
      {items.length > first && !all && <button type="button" onClick={show} className="mt-1 rounded-sm text-xs text-muted hover:text-text">{rich("shared.show-more", items.length - first)}</button>}
    </>
  );
}

export function Cite({ c, short }: { c: Citation; short?: boolean }) {
  const lines = c.end > c.start ? `${c.start}–${c.end}` : `${c.start}`;
  return (
    <button type="button" data-testid="citation" data-path={c.path} data-start={c.start} onClick={() => openCode(c.path, c.start, c.end)} title={say("shared.lines", c.title, c.path, lines, c.why ? `\n${c.why}` : "")} aria-label={say("shared.open-line", c.title, c.path, c.start)}
      className={cx("rounded-sm border border-line-strong/40 bg-raised font-mono text-2xs text-muted transition-colors hover:border-marker-text hover:bg-marker-wash hover:text-text", short ? "mx-0.5 px-1 align-[0.1em]" : "flex min-w-0 items-center gap-1.5 px-1.5 py-1 text-left")}>
      {short ? c.id.slice(1) : <><span className="text-text">{c.id.slice(1)}</span><span className="truncate">{where(c.path, c.start, c.end)}</span></>}
    </button>
  );
}

export const Engine = ({ name, cached, version, testid }: { name: string; cached?: boolean; version?: number; testid?: string }) => <span data-testid={testid} className="text-2xs text-faint">{rich("shared.written-by", name)}{version ? say("shared.version", version) : ""}{cached ? say("shared.saved-answer") : ""}</span>;

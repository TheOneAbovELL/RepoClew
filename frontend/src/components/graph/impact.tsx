"use client";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";
import { segment, segments, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { symbolProps } from "@/components/ui/symbol-menu";
import { Address, More, Name, Place } from "@/components/workspace/shared";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { KINDS, num, plural, where } from "@/lib/format";
import { baseName } from "@/lib/tree";
import type { ContractFields, Impact, ImpactItem, ImpactLevel, PathImpact, Reached, Risk } from "@/lib/types";
import { openCode } from "@/lib/workspace";

const RISK = { low: ["Low risk", 1], medium: ["Medium risk", 2], high: ["High risk", 3] } as const;
const LEVELS: { id: ImpactLevel; label: string; about: string }[] = [
  { id: "direct", label: "Direct", about: "Uses it without anything in between." }, { id: "transitive", label: "Further away", about: "Relies on it through other code." },
  { id: "possible", label: "Possible", about: "Linked by a likely match, not a proven one." }, { id: "uncertain", label: "Uncertain", about: "Only the name or a weak hint points there. Look before you rely on it." },
];

export function RiskNote({ risk }: { risk: Risk }) {
  const [label, level] = risk.level === "not known" ? ["Risk not known", 0] : RISK[risk.level];
  return (
    <div data-testid="impact-risk" data-level={risk.level} className={cx("mb-6 rounded-xl border bg-panel p-4", level ? "border-line" : "border-dashed border-line-strong")}>
      <p className="flex items-center gap-2.5 text-[0.9375rem] font-semibold">{level ? <><span aria-hidden className="flex items-end gap-0.5">{[1, 2, 3].map((n) => <span key={n} className={cx("w-1", n <= level ? "bg-text" : "bg-line-strong/40")} style={{ height: 4 + n * 3 }} />)}</span>{label} to change</> : label}</p>
      {!level && <p className="mt-0.5 text-[0.8125rem] text-muted">Too little of it could be judged. That is not the same as a low risk.</p>}
      {risk.reasons.length > 0 && <ul className="mt-2.5 grid gap-1.5 text-[0.8125rem] text-muted">{risk.reasons.map((r, i) => <li key={i} className="relative pl-3.5 before:absolute before:top-[0.55em] before:left-0.5 before:size-1 before:rounded-full before:bg-line-strong"><Inline text={r} /></li>)}</ul>}
    </div>
  );
}

/** Four rings of places, nearest first. The buttons say how many there are and choose the list. */
export function Levels({ list, name }: { list: Reached["levels"]; name: string }) {
  const levels = LEVELS.map((l) => ({ ...l, ...(list?.find((x) => x.level === l.id) ?? { total: 0, items: [] }) })), total = levels.reduce((n, l) => n + l.total, 0);
  const [picked, setPicked] = useState<ImpactLevel | null>(null), now = levels.find((l) => l.id === picked) ?? levels.find((l) => l.total > 0) ?? levels[0]!;
  const tests = now.total === now.items.length ? now.items.filter((x) => x.test).length : 0; // Only when all of them are here to be counted.
  if (!total) return <p className="text-[0.8125rem] text-muted">Nothing in this repository was found to depend on <span className="font-medium text-text">{name}</span>.</p>;
  return (
    <>
          <div role="radiogroup" aria-label="How close" onKeyDown={arrows()} className={cx(segments, "grid grid-cols-4")}>
            {levels.map((l) => <button key={l.id} type="button" role="radio" aria-checked={now.id === l.id} tabIndex={now.id === l.id ? 0 : -1} disabled={!l.total} data-testid={`impact-level-${l.id}`} onClick={() => setPicked(l.id)} className={cx("min-w-0 px-1 py-1.5 text-xs disabled:opacity-60", segment(now.id === l.id))}><span className="block text-base leading-snug font-semibold tabular-nums">{num(l.total)}</span><span className="block truncate">{l.label}</span></button>)}
          </div>
          <p className="mt-2 mb-1 text-xs text-muted">{now.about}{tests > 0 && ` Tests among them: ${num(tests)}.`}</p>
          <div key={now.id}><More items={now.items} first={8}>{(x, i) => <Item key={i} x={x} />}</More></div>
          {now.total > now.items.length && <p className="mt-1 text-xs text-muted">The first {num(now.items.length)} of {num(now.total)} are listed.</p>}
    </>
  );
}

/** Which fields of the answer and the request are written, read and sent. What does not fit comes first. */
function Fields({ f }: { f: ContractFields }) {
  const wrong = [...f.answer.unmatched.filter((u) => !u.declared), ...f.request.unmatched], partly = !f.answer.complete || !f.request.complete;
  return (
    <details data-testid="contract-fields" className="mb-1 pl-1.5 text-xs" open={wrong.length > 0}>
      <summary className="w-fit rounded-sm text-muted hover:text-text">{wrong.length ? `${plural(wrong.length, "field does", "fields do")} not fit` : `Fields: ${f.answer.fields.length} answered, ${f.request.fields.length} accepted`}</summary>
      <div className="mt-1.5 grid gap-3 border-l border-line pl-3">
        {wrong.length > 0 ? <div>{wrong.map((u, i) => <Place key={i} path={u.path} start={u.line} end={u.line} title={<code className="text-xs">{u.name}</code>} note={where(u.path, u.line)} text={u.text} aside={<Sure certainty={u.certainty} />} />)}</div>
          : <p className="text-muted">{partly ? "Not every field can be seen in the source, so nothing can be said about fields that do not fit." : "Every field that is read is answered, and every field that is sent is accepted, as far as the requests found here show."}</p>}
        {f.answer.fields.length > 0 && <div><p className="mb-0.5 font-medium">In the answer</p>{f.answer.fields.map((x, i) => { const read = x.read_by.filter((r) => !r.declared); return <details key={i} className="py-0.5"><summary className="rounded-sm hover:bg-hover"><code>{x.name}</code><span className="text-muted">{x.when === "error" ? ", in errors" : ""}, {read.length ? `read in ${plural(read.length, "place")}` : "no place that reads it was found"}{x.source === "framework" && ", added by the framework"}</span></summary><div className="pl-3">{x.path && <Place path={x.path} start={x.line} end={x.line} title={<span className="font-normal">Written here</span>} note={where(x.path, x.line)} aside={<Sure certainty={x.certainty} />} />}{x.read_by.map((r, k) => <Place key={k} symbol={r.symbol} path={r.path} start={r.line} end={r.line} title={<code className="text-xs font-normal break-all">{r.code}</code>} note={`${r.declared ? "named in a type, not read" : `read${r.symbol?.name ? ` in ${r.symbol.name}` : ""}`} at ${where(r.path, r.line)}`} aside={<Sure certainty={r.certainty} />} />)}</div></details>; })}</div>}
        {f.request.fields.length > 0 && <div><p className="mb-0.5 font-medium">In the request</p>{f.request.fields.map((x, i) => <details key={i} className="py-0.5"><summary className="rounded-sm hover:bg-hover"><code>{x.name}</code><span className="text-muted">{x.required ? ", needed" : ", optional"}{x.where === "query" && ", in the address"}, {x.sent_by.length ? `sent from ${plural(x.sent_by.length, "place")}` : "no place that sends it was found"}</span></summary><div className="pl-3"><Place path={x.path} start={x.line} end={x.line} title={<span className="font-normal">Accepted here</span>} note={where(x.path, x.line)} />{x.sent_by.map((r, k) => <Place key={k} symbol={r.symbol} path={r.path} start={r.line} end={r.line} title={<span className="font-normal">Sent{r.symbol?.name ? ` by ${r.symbol.name}` : ""}</span>} note={where(r.path, r.line)} aside={<Sure certainty={r.certainty} />} />)}</div></details>)}</div>}
        {f.limits.map((l, i) => <p key={i} className="text-muted">{l}</p>)}
      </div>
    </details>
  );
}

/** What may need attention when a function, a file or a folder changes, nearest first. Each place says why it is listed. */
export function ImpactView({ impact: d, name }: { impact: Impact | PathImpact; name: string }) {
  const params = (d.parameters ?? []).filter((p) => p.passed_by.length || p.left_out || p.unclear);
  return (
    <div data-testid="impact">
      {d.risk && <RiskNote risk={d.risk} />}
      <Levels list={d.levels} name={name} />
      {!!d.unresolved?.count && <p data-testid="unresolved" className="mt-3 border-l border-dashed border-line-strong pl-3 text-xs text-muted">{d.unresolved.text}</p>}
      {!!d.contracts?.length && <Part title="Addresses that can change behaviour" testid="impact-contracts"><More items={d.contracts} first={4}>{(e, i) => <Place key={i} path={e.file} start={e.line} end={e.line} title={<Address method={e.method} path={e.path} doubt={e.note ?? ""} />} text={e.why} aside={<Sure certainty={e.certainty} />} below={e.fields && <Fields f={e.fields} />} />}</More></Part>}
      {params.length > 0 && <Part title="Parameters, and who passes them" testid="impact-parameters">{params.map((p) => (
        <details key={p.name} className="py-0.5"><summary className="rounded-sm text-[0.8125rem] hover:bg-hover"><code className="text-xs font-medium">{p.name}</code>{p.optional && <span className="text-xs text-faint"> optional</span>}<span className="text-xs text-muted">, {[p.passed_by.length ? `passed in ${plural(p.passed_by.length, "place")}` : "", p.left_out ? `left out in ${plural(p.left_out, "place")}` : "", p.unclear ? `unclear in ${plural(p.unclear, "place")}` : ""].filter(Boolean).join(", ")}</span></summary>
          <div className="pl-4"><More items={p.passed_by} first={5}>{(u, i) => <Place key={i} symbol={u.symbol} path={u.path} start={u.line} end={u.line} title={<code className="text-xs font-normal break-all">{u.text}</code>} note={`${u.symbol.name ? `${u.symbol.name} at ` : ""}${where(u.path, u.line)}`} aside={<Sure certainty={u.certainty} />} />}</More></div></details>
      ))}</Part>}
      {!!d.fields?.length && <Part title="Fields, and who uses them" testid="impact-fields">{d.fields.map((f) => (
        <details key={f.name} className="py-0.5"><summary className="rounded-sm text-[0.8125rem] hover:bg-hover"><code className="text-xs font-medium">{f.name}</code><span className="text-xs text-muted">, used in {plural(f.total, "place")}</span></summary>
          <div className="pl-4"><More items={f.used_by} first={5}>{(u, i) => <Place key={i} symbol={u.symbol} path={u.path} start={u.line} end={u.line} title={u.symbol.name ?? baseName(u.path)} note={`${where(u.path, u.line)}`} aside={<Sure certainty={u.certainty} />} />}</More></div></details>
      ))}</Part>}
      {([["Settings that steer it", "impact-configuration", d.configuration], ["Stored data", "impact-data", d.data]] as const).map(([title, id, list]) => !!list?.length && <Part key={id} title={title} testid={id}><More items={list} first={4}>{(x, i) => <Place key={i} symbol={x.symbol} path={x.path} start={x.line} end={x.line} title={x.name} note={`${where(x.path, x.line)}`} text={x.why} aside={<Sure certainty={x.certainty} />} />}</More></Part>)}
      {(d.modules?.length ?? 0) > 1 && <Part title="By folder" testid="impact-modules"><More items={d.modules!} first={5}>{(m) => <p key={m.path} className="flex justify-between gap-3 px-1.5 py-0.5 text-[0.8125rem]"><span className="min-w-0 truncate font-mono text-xs">{m.name}</span><span className="shrink-0 text-xs text-muted tabular-nums">{plural(m.direct + m.transitive + m.possible + m.uncertain, "place")}</span></p>}</More></Part>}
      <Part title="Tests that cover it" testid="impact-tests">{d.tests.length ? <More items={d.tests} first={5}>{(t) => <FileButton key={t} path={t} onClick={() => openCode(t)} />}</More> : <p className="px-1.5 text-[0.8125rem] text-muted">No test was found that calls it.</p>}</Part>
      {!!d.owners?.length && <p className="mt-4 text-xs text-muted" data-testid="impact-owners">Owned by {d.owners.slice(0, 5).map((o) => o.owners.join(", ")).join("; ")}{d.owners.length > 5 && ` and ${num(d.owners.length - 5)} more`}, as {d.owners[0]!.path} says.</p>}
      {d.truncated && <p className="mt-3 text-xs text-muted">There is more than can be listed here.</p>}
      {d.limits && <p className="mt-4 text-xs text-muted">{d.limits}</p>}
    </div>
  );
}

/** A place with its reason. The way that leads there, line by line, opens on demand. */
function Item({ x }: { x: ImpactItem }) {
  const [on, setOn] = useState(false), s = x.symbol, line = x.via.at(-1)?.line ?? s.start ?? 1, Icon = on ? ChevronDown : ChevronRight;
  return (
    <div data-testid="impact-item" className="py-0.5">
      <div className="flex items-start gap-1">
        <button type="button" aria-expanded={on} aria-label={`${on ? "Hide" : "Show"} how ${s.name ?? baseName(x.path)} is reached`} onClick={() => setOn(!on)} className="mt-0.5 rounded-sm p-1 text-faint hover:bg-hover hover:text-text"><Icon className="size-3" aria-hidden /></button>
        <button type="button" {...symbolProps(s)} onClick={() => (s.path ? openCode(s.path, s.start, s.end) : openCode(x.path, line))} className="min-w-0 flex-1 rounded-md px-1 py-1 text-left hover:bg-hover">
          <span className="text-[0.8125rem] font-medium break-all">{s.name ?? baseName(x.path)}</span>{x.test && <span className="text-2xs text-faint"> test</span>}
          <span className="block truncate text-2xs text-faint">{x.path}</span><span className={cx("text-xs text-muted", on ? "block" : "line-clamp-2")}>{x.why}</span>
        </button>
        <span className="shrink-0 pt-1.5"><Sure certainty={x.certainty} /></span>
      </div>
      {on && <ol className="mb-1 ml-7 border-l border-line-strong pl-3 text-xs text-muted">{x.via.map((v, i) => <li key={i} className="py-0.5">{v.kind === "mention" ? "contains the name" : KINDS[v.kind] ?? v.kind} <span className="font-medium text-text">{v.name || "it"}</span> at <Name symbol={{ name: baseName(v.path), path: v.path, start: v.line, end: v.line }}>{where(v.path, v.line)}</Name></li>)}</ol>}
    </div>
  );
}
const Part = ({ title, children, testid }: { title: string; children: ReactNode; testid: string }) => <section data-testid={testid} className="mt-5"><h4 className="mb-1 text-xs font-medium text-muted">{title}</h4>{children}</section>;
const FileButton = ({ path, onClick }: { path: string; onClick: () => void }) => <button type="button" onClick={onClick} className="-mx-1.5 rounded-md px-1.5 py-1 text-left font-mono text-xs break-all hover:bg-hover">{path}</button>;

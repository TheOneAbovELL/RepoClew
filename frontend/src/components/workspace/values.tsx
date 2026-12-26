"use client";
import { ArrowDown, ArrowUp, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button, ErrorState, IconButton, segment, segments, SkeletonText, smallSelectClass, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { ReachView } from "@/components/graph/reach";
import { isMissing } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { useRepoData } from "@/lib/hooks";
import { endsOf, stepWords, traceSteps, type TraceStep } from "@/lib/trace";
import { where } from "@/lib/format";
import type { DataFlow, Trace } from "@/lib/types";
import { followValue, goTo, goToStep, point, stopFollowing, useWork, type Following, type ValueView } from "@/lib/workspace";
import { Limits } from "./behaviour";
import { Block, Name, Place, usePointer } from "./shared";

const VIEWS: { id: ValueView; label: string }[] = [{ id: "here", label: "In this function" }, { id: "forward", label: "Goes to" }, { id: "backward", label: "Comes from" }];

/** One variable: inside its function, or followed forward and backward through the functions it passes. */
export function Values({ repo, path, line }: { repo: string; path: string; line: number }) {
  const following = useWork((s) => s.following), view = useWork((s) => s.valueView), word = useWork((s) => s.word), [picked, setPicked] = useState("");
  // While a value is followed, the reader moves through other functions. The value stays the same.
  const at = following ? { path: following.path, line: following.line } : { path, line };
  const all = useRepoData<DataFlow>(repo, "data-flow", at), known = all.data?.names ?? [];
  const name = following?.name ?? [picked, word].find((n) => known.includes(n)) ?? "", options = name && !known.includes(name) ? [name, ...known] : known;
  if (all.isError && !following) return isMissing(all.error) ? null : <ErrorState className="m-4" error={all.error} onRetry={() => void all.refetch()} />;
  const show = (v: ValueView, n = name) => { if (v === "here") { stopFollowing(); setPicked(n); } else if (n) followValue(at.path, at.line, n, v); else useWork.setState({ valueView: v }); };
  return (
    <>
      <Block title="Follow one value">
        {!all.data && !following ? <SkeletonText /> : !options.length ? <p className="text-[0.8125rem] text-muted">{all.data?.reason || "This function has no variables that could be followed."}</p> : (
          <>
            <select data-testid="value-name" aria-label="Variable" className={cx(smallSelectClass, "font-mono")} value={name} onChange={(e) => { setPicked(e.target.value); if (view !== "here") show(view, e.target.value); }}><option value="" disabled>Choose a variable</option>{options.map((n) => <option key={n}>{n}</option>)}</select>
            <div role="radiogroup" aria-label="How far to follow it" onKeyDown={arrows()} className={cx(segments, "mt-2 flex")}>
              {VIEWS.map((v) => <button key={v.id} type="button" role="radio" aria-checked={view === v.id} tabIndex={view === v.id ? 0 : -1} data-testid={`value-view-${v.id}`} onClick={() => show(v.id)} className={cx("flex-1 px-1.5 py-1 text-xs", segment(view === v.id))}>{v.label}</button>)}
            </div>
            <div className="mt-3">{!name ? <p className="text-[0.8125rem] text-muted">Choose one to see where its value comes from and where it goes. In the code, Alt T follows the variable at the cursor.</p> : following ? <TracePanel repo={repo} f={following} /> : <Here repo={repo} path={path} line={line} name={name} />}</div>
          </>
        )}
      </Block>
      <Outside key={`${path}:${line}`} repo={repo} path={path} line={line} />
    </>
  );
}

function Outside({ repo, path, line }: { repo: string; path: string; line: number }) {
  const [on, setOn] = useState(false);
  return (
    <Block title="Values from outside">
      {on ? <ReachView repo={repo} at={{ path, line }} /> : <><p className="text-[0.8125rem] text-muted">Requests, forms, files and settings bring in values that nobody here chose. See which of them arrive at a database, a file, another program, the network or a page from this function.</p><Button size="sm" className="mt-2.5" data-testid="reach-open" onClick={() => setOn(true)}>Look for them</Button></>}
    </Block>
  );
}

// ---- through functions ---------------------------------------------------------------
function useTrace(repo: string, f: Following | null) {
  const q = useRepoData<Trace>(repo, "trace", { path: f?.path ?? "", line: f?.line ?? 1, name: f?.name ?? "", direction: f?.direction ?? "forward" }, { enabled: !!f });
  return { q, steps: useMemo(() => (q.data?.supported ? traceSteps(q.data) : []), [q.data]) };
}

function TracePanel({ repo, f }: { repo: string; f: Following }) {
  const { q, steps } = useTrace(repo, f), d = q.data, ends = endsOf(steps, f.direction);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText lines={6} />;
  if (!d.supported) return <p className="text-[0.8125rem] text-muted">{d.reason || "This language is not covered yet."}</p>;
  return (
    <div data-testid="trace-panel" data-name={f.name} data-direction={f.direction}>
      <p className="mb-2 text-xs text-muted">Following <code className="ic">{f.name}</code>{d.symbol.name && <> from <Name symbol={d.symbol} /></>}. It stays here while you move through the code.</p>
      {ends.length > 0 && <div data-testid="trace-ends" className="mb-2 border-l-2 border-marker-text pl-3">{ends.map((e) => <p key={e.kind} className="py-0.5 text-[0.8125rem]"><span className="font-medium">{e.words}</span><span className="text-xs text-muted">{e.steps.slice(0, 5).map((i, k) => <span key={i}>{k ? ", " : " at "}<button type="button" onClick={() => goToStep(i, steps[i]!.node)} className="rounded-sm text-text underline decoration-line-strong underline-offset-3">step {i + 1}</button></span>)}{e.steps.length > 5 && ` and ${e.steps.length - 5} more`}</span></p>)}</div>}
      <ol>{steps.map((s, i) => <StepRow key={s.node.id} s={s} before={steps[i - 1]} on={i === f.step} direction={f.direction} open={() => goToStep(i, s.node)} />)}</ol>
      {steps.length === 1 && <p className="mt-2 text-[0.8125rem] text-muted">{f.direction === "forward" ? "It does not go anywhere from here." : "Nothing before this was found."}</p>}
      {d.truncated && <p className="mt-2 text-xs text-muted">There are more steps than can be listed here.</p>}
      <div className="-mx-4 mt-4 -mb-4"><Limits list={d.limits} /></div>
    </div>
  );
}

function StepRow({ s, before, on, direction, open }: { s: TraceStep; before?: TraceStep; on: boolean; direction: Following["direction"]; open: () => void }) {
  const n = s.node, pointer = usePointer(n.path, n.line, n.line), fresh = !before || before.node.symbol.id !== n.symbol.id || before.node.path !== n.path, end = !!n.sink || !!n.source;
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => { // Keeps the current step in sight, also when it was reached from the bar above the code.
    const pane = on ? row.current?.closest("[data-scroll]") : null;
    if (!row.current || !pane) return;
    const r = row.current.getBoundingClientRect(), p = pane.getBoundingClientRect();
    if (r.top < p.top + 60 || r.bottom > p.bottom) pane.scrollBy({ top: r.top - p.top - p.height / 2 });
  }, [on]);
  return (
    <li ref={row} style={{ paddingLeft: Math.min(s.depth, 4) * 10 }}>
      {fresh && <p className="flex items-baseline gap-1.5 pt-2 pb-0.5 text-xs">{n.symbol.name ? <Name symbol={n.symbol} /> : <span className="font-medium">Outside a function</span>}<span className="truncate text-2xs text-faint">{where(n.path)}</span></p>}
      <div className={cx("flex items-start gap-2 border-l-2 pl-2", s.how && s.certainty === "inferred" ? "border-dashed border-line-strong" : "border-line-strong")}>
        <button type="button" data-testid="trace-step" data-path={n.path} data-line={n.line} data-role={n.role} data-current={on || undefined} aria-current={on ? "step" : undefined} onClick={open} {...pointer} className={cx("min-w-0 flex-1 rounded-sm px-1.5 py-1 text-left", on ? "bracketed" : "hover:bg-hover")}>
          <span className="block text-xs text-muted"><span className={cx(end && "font-medium text-text")}>{stepWords(s, direction)}</span>, line {n.line}</span><code className="line-clamp-2 text-xs break-all">{n.text}</code>
        </button>
        {s.how && <span className="shrink-0 pt-1"><Sure certainty={s.certainty} /></span>}
      </div>
    </li>
  );
}

/** Above the code while a value is followed: the way through the steps when the list is out of sight, as on a phone. */
export function TraceBar({ repo }: { repo: string }) {
  const f = useWork((s) => s.following), { steps } = useTrace(repo, f);
  if (!f || steps.length === 0) return null;
  const go = (i: number) => { const s = steps[i]; if (s) goToStep(i, s.node); }, now = steps[f.step];
  return (
    <div role="group" aria-label={`Following ${f.name}`} data-testid="trace-bar" className="flex h-9 shrink-0 items-center gap-1 border-b border-line bg-marker-wash px-3 text-xs">
      <p aria-live="polite" className="mr-auto min-w-0 truncate"><span className="font-medium">Following <code className="font-mono">{f.name}</code></span><span className="text-muted">, step {f.step + 1} of {steps.length}{now && `: ${stepWords(now, f.direction).toLowerCase()}`}</span></p>
      <IconButton label="Step before" keys="alt+," data-testid="trace-prev" disabled={f.step <= 0} onClick={() => go(f.step - 1)}><ArrowUp className="size-3.5" /></IconButton>
      <IconButton label="Next step" keys="alt+." data-testid="trace-next" disabled={f.step >= steps.length - 1} onClick={() => go(f.step + 1)}><ArrowDown className="size-3.5" /></IconButton>
      <IconButton label="Stop following" data-testid="trace-stop" onClick={stopFollowing}><X className="size-3.5" /></IconButton>
    </div>
  );
}

// ---- inside one function ----------------------------------------------------------
const DEFINED: Record<string, string> = { parameter: "passed in", assignment: "set", update: "changed", loop: "set by the loop", import: "imported", outer: "comes from outside" };
const USED: Record<string, string> = { read: "read", condition: "decides", argument: "handed over", returned: "returned", update: "changed" };
const ROW = 40;

function Here({ repo, path, line, name }: { repo: string; path: string; line: number; name: string }) {
  const q = useRepoData<DataFlow>(repo, "data-flow", { path, line, name }, { keep: true }), d = q.data;
  const rows = d?.supported ? [...d.definitions.map((x) => ({ ...x, def: true, what: DEFINED[x.kind] ?? x.kind })), ...d.uses.map((x) => ({ ...x, def: false, from: [] as string[], what: USED[x.kind] ?? x.kind }))].sort((a, b) => a.line - b.line || Number(b.def) - Number(a.def)) : [];
  const y = (i: number) => i * ROW + ROW / 2;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <SkeletonText />;
  return (
    <div data-testid="data-flow">
          {rows.length === 0 ? <p className="mt-2 text-[0.8125rem] text-muted">{d.reason || "No use of it was found."}</p> : (
            <div className="relative mt-3" aria-busy={q.isPlaceholderData}>
              <svg aria-hidden width="34" height={rows.length * ROW} className="absolute top-0 left-0">
                {d.links.map((l, i) => {
                  const a = rows.findIndex((r) => r.def && r.line === l.from), b = rows.findIndex((r) => !r.def && r.line === l.to);
                  if (a < 0 || b < 0) return null;
                  const bend = 30 - Math.min(24, 6 + Math.abs(b - a) * 5);
                  return <path key={i} d={`M31 ${y(a)} C ${bend} ${y(a)}, ${bend} ${y(b)}, 31 ${y(b)}`} fill="none" stroke="var(--border-strong)" strokeWidth="1.25" strokeDasharray={l.certainty === "verified" ? undefined : "3 3"} />;
                })}
                {rows.map((r, i) => <circle key={i} cx="31" cy={y(i)} r="3" fill={r.def ? "var(--text)" : "var(--panel)"} stroke="var(--text)" />)}
              </svg>
              <ol>{rows.map((r, i) => (
                <li key={i} style={{ height: ROW }}><button type="button" onMouseEnter={() => point({ start: r.line, end: r.line })} onMouseLeave={() => point(null)} onFocus={() => point({ start: r.line, end: r.line })} onBlur={() => point(null)} onClick={() => goTo(path, r.line)} className="ml-10 flex h-full w-[calc(100%-2.5rem)] flex-col justify-center rounded-md px-1.5 text-left hover:bg-hover">
                  <span className="text-2xs text-muted">Line {r.line}, {r.what}{r.from.length > 0 && <> from <span className="font-mono">{r.from.join(", ")}</span></>}</span><code className="block max-w-full truncate text-xs" title={r.text}>{r.text}</code>
                </button></li>
              ))}</ol>
              <p className="mt-1 pl-10 text-2xs text-faint">Filled: the value is set. Open: the value is used.</p>
            </div>
          )}
          {d.crossings.length > 0 && <div className="mt-3"><h4 className="mb-1 text-xs text-faint">Crosses into other functions</h4>{d.crossings.map((c, i) => c.symbol?.path && <Place key={i} path={c.symbol.path} start={c.direction === "in" ? c.line : (c.symbol.start ?? 1)} end={c.direction === "in" ? c.line : (c.symbol.end ?? c.symbol.start ?? 1)} title={c.symbol.name} note={where(c.symbol.path, c.direction === "in" ? c.line : c.symbol.start)} text={c.direction === "out" ? `Receives it${c.parameter ? ` as \`${c.parameter}\`` : ""} on line ${c.line}` : `Hands over${c.text ? ` \`${c.text}\`` : " a value"} on line ${c.line}`} aside={<Sure certainty={c.certainty} />} />)}</div>}
          {d.notes.filter(Boolean).map((n, i) => <p key={i} className="mt-2 text-xs text-muted"><Inline text={n} /></p>)}
    </div>
  );
}

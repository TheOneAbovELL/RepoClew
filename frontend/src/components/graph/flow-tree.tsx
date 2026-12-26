"use client";
import { rich, say } from "@/lib/say";
import { ArrowDown, ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Legend, Sure, Tip } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { LayerTile } from "@/components/ui/glyph";
import { symbolProps } from "@/components/ui/symbol-menu";
import { Guards, RaiseRow } from "@/components/workspace/behaviour";
import { Address, doubtOf, More, Name, Only, Place } from "@/components/workspace/shared";
import { cx } from "@/lib/cx";
import { arrange, stepsIn, type Later } from "@/lib/flow";
import { plural } from "@/lib/format";
import { hueVar } from "@/lib/hues";
import { hueOfLayer, layerOfStage } from "@/lib/relations";
import { baseName } from "@/lib/tree";
import type { Answer, Flow, FlowNode, SymbolRef } from "@/lib/types";
import { openCode } from "@/lib/workspace";

const open = (s: SymbolRef) => openCode(s.path, s.start, s.end);
const Part = ({ title, about, children, testid }: { title: string; about?: string; children: ReactNode; testid: string }) => <section data-testid={testid} className="mt-6"><h4 className="mb-1 text-xs font-medium text-muted">{title}</h4>{about && <p className="mb-1.5 text-xs text-muted">{about}</p>}{children}</section>;

/** One operation from its start to its last call. Indentation means “called by the step above”. */
export function FlowTree({ flow }: { flow: Flow }) {
  const { root, before, later } = arrange(flow), s = root.symbol, answers = flow.response ?? [];
  // An answer with an error code is an error that leaves as well. It is listed once, as the answer.
  const leaving = (flow.raises ?? []).filter((r) => r.escapes && !answers.some((a) => a.line === r.line && (a.path || s.path) === r.path)), caught = (flow.raises ?? []).filter((r) => !r.escapes);
  return (
    <div>
      <Legend className="mb-4" />
      <Callers list={flow.upstream} />
      {!!flow.guards?.length && (
        <div data-testid="flow-guards" className="my-3">
          <h4 className="mb-1 text-xs font-medium text-muted">{say("flow-tree.runs-before-it")}</h4>
          <Guards list={flow.guards} quiet />
          {before.some((n) => n.children.length > 0) && <Folded label={say("flow-tree.show-what-they-call")}>{before.filter((n) => n.children.length > 0).map((n, i) => <Branch key={i} node={n} depth={1} />)}</Folded>}
        </div>
      )}
      <Branch node={root} depth={0} />
      {answers.length > 0 && <Part title={say("flow-tree.how-it-answers")} testid="flow-response"><More items={answers} first={4}>{(a, i) => <AnswerRow key={i} a={a} path={a.path || s.path} />}</More></Part>}
      {(leaving.length > 0 || caught.length > 0) && (
        <Part title={say("flow-tree.errors")} testid="flow-errors">
          {leaving.length > 0 ? <More items={leaving} first={3}>{(r, i) => <RaiseRow key={i} r={r} own={s.id} quiet />}</More> : <p className="text-[0.8125rem] text-muted">{say("flow-tree.none-was-found-that-leaves-it")}</p>}
          {caught.length > 0 && <Folded label={say("flow-tree.caught-on-the-way", plural(caught.length, "error"))}>{caught.map((r, i) => <RaiseRow key={i} r={r} own={s.id} quiet />)}</Folded>}
        </Part>
      )}
      {later.length > 0 && <Part title={say("flow-tree.later")} about={say("flow-tree.handed-to-a-queue-an-event")} testid="flow-later"><LaterList list={later} /></Part>}
      <div className="mt-5 grid gap-1 text-xs text-muted">{(flow.limits ?? [say("flow-tree.read-from-the-source-not-from")]).map((t, i) => <p key={i}><Inline text={t} /></p>)}{flow.truncated && <p>{say("flow-tree.only-the-first-part-is-shown")}</p>}</div>
    </div>
  );
}

/** The way that leads here, from where it starts. A long one shows both ends and folds the middle away. */
function Callers({ list }: { list: Flow["upstream"] }) {
  const [all, setAll] = useState(false), known = list.filter((u) => u.symbol), folded = !all && known.length > 3 ? known.length - 2 : 0;
  if (!known.length) return null;
  const shown = folded ? [known[0]!, known[known.length - 1]!] : known;
  return (
    <ol className="mb-1">
      {shown.map((u, i) => (
        <li key={`${u.symbol!.path}:${u.symbol!.start}:${i}`}>
          <Step symbol={u.symbol!} stage={u.stage} quiet />
          <div className="flex items-center gap-2 py-0.5 pl-2.5 text-2xs text-muted"><ArrowDown className="size-3.5" aria-hidden /><Sure quiet certainty={u.certainty} provenance={u.provenance} />{u.alternatives > 0 && <span>{rich("flow-tree.one-of-callers", u.alternatives + 1)}</span>}
            {folded > 0 && i === 0 && <button type="button" onClick={() => setAll(true)} className="rounded-sm underline underline-offset-3 hover:text-text">{say("flow-tree.show-callers-between", folded)}</button>}</div>
        </li>
      ))}
    </ol>
  );
}

const LaterList = ({ list }: { list: Later[] }) => (
  <ol className="border-l-2 border-dotted border-line-strong pl-3">{list.map(({ node, by }, i) => <li key={i} className="py-1"><p className="px-2 text-xs text-muted">{rich("flow-tree.started-by-line", <Name symbol={by} />, node.line)}{node.label && <>{rich("flow-tree.as", <code className="ic">{node.label}</code>)}</>}</p><Branch node={node} depth={1} /></li>)}</ol>
);

function Folded({ label, children }: { label: string; children: ReactNode }) {
  const [on, setOn] = useState(false), Icon = on ? ChevronDown : ChevronRight;
  return <div><button type="button" aria-expanded={on} onClick={() => setOn(!on)} className="flex items-center gap-1 rounded-sm px-1 py-0.5 text-xs text-muted hover:text-text"><Icon className="size-3.5" aria-hidden />{label}</button>{on && <div className="mt-0.5">{children}</div>}</div>;
}

/** The branch that leads to a step has the colour of what it reaches. */
const rail = (n: FlowNode) => `color-mix(in srgb, ${hueVar(hueOfLayer(layerOfStage(n.stage)))} 60%, var(--border))`;
/** The first two levels are open. Deeper ones are one press away, so that a long operation stays readable. */
function Branch({ node: n, depth }: { node: FlowNode; depth: number }) {
  const list = <ol className="ml-5.5">{n.children.map((c, i) => <li key={i} className={cx("relative border-l-2 pt-0.5 pl-3.5", c.certainty === "verified" ? "border-solid" : "border-dashed", "last:border-transparent!")} style={{ borderColor: rail(c) }}><span aria-hidden className={cx("absolute top-0 -left-0.5 h-5.5 w-3.5 rounded-bl-lg border-b-2 border-l-2", c.certainty === "verified" ? "border-solid" : "border-dashed")} style={{ borderColor: rail(c) }} /><Branch node={c} depth={depth + 1} /></li>)}</ol>;
  return (
    <div>
      <Step symbol={n.symbol} stage={n.stage} current={!depth} node={depth ? n : undefined} endpoint={n.endpoint && <Address method={n.endpoint.method} path={n.endpoint.path} doubt={doubtOf(n.endpoint)} />} cut={n.cut} />
      {n.children.length > 0 && (depth < 2 ? list : <div className="ml-8"><Folded label={say("flow-tree.inside", plural(stepsIn(n), "step"))}>{list}</Folded></div>)}
    </div>
  );
}

function Step({ symbol: s, stage, current, quiet, endpoint, node: n, cut }: { symbol: SymbolRef; stage: string; current?: boolean; quiet?: boolean; endpoint?: ReactNode; node?: FlowNode; cut?: string }) {
  const when = n?.conditions ?? [], words = n ? [n.repeats && say("flow-tree.in-a-loop"), n.waits && say("flow-tree.waits-for-it"), n.state === "framework" && say("flow-tree.started-by-the-framework"), n.state === "possible" && !when.length && say("flow-tree.may-be-skipped")].filter(Boolean) : [];
  return (
    <div className="flex items-start gap-2" data-testid={n || current ? "flow-step" : undefined} data-state={n?.state ?? (current ? "established" : undefined)}>
      <button type="button" onClick={() => open(s)} {...symbolProps(s)} title={`${s.path}:${s.start}`} className={cx("flex min-w-0 flex-1 items-start gap-2.5 rounded-md px-1.5 py-1.5 text-left transition-colors", current ? "selected" : "hover:bg-hover")}>
        <LayerTile plain layer={layerOfStage(stage)} kind="symbol" className="mt-0.5 size-4 [&_svg]:size-3.5" />
        <span className="min-w-0 flex-1">{when.length > 0 && <Only when={when} className="mb-0.5" />}
        <span className="flex flex-wrap items-baseline gap-x-2"><span className={cx("text-[0.8125rem] break-all", quiet ? "" : "font-medium")}>{s.name}</span>{endpoint}{stage !== "Code" && <span className="text-2xs text-faint">{stage}</span>}{words.length > 0 && <span className="text-2xs text-muted">{words.join(", ")}</span>}</span>
        {s.summary && (current || s.summary_source === "documentation") && <span className="block text-xs text-muted">{s.summary}</span>}
        {cut && <span className="block text-xs text-faint">{cut}</span>}</span>
      </button>
      {n && <span className="flex shrink-0 flex-col items-end gap-0.5 pt-2"><Sure quiet certainty={n.certainty} provenance={how(n)} />
        <Tip label={<span>{n.note || say("flow-tree.open-the-line-that-it-in", n.state === "framework" ? "names" : "calls", baseName(n.at))}<span className="block text-muted">{how(n)}</span></span>}><button type="button" onClick={() => openCode(n.at, n.line)} aria-label={say("flow-tree.line-where-is-called", n.line, s.name)} className="rounded-sm font-mono text-2xs text-faint hover:text-text">:{n.line}</button></Tip></span>}
    </div>
  );
}

/** By which means the call was found, for the hint on its line. */
const how = (n: FlowNode) => say("flow-tree.line", n.provenance || n.via, n.label ? ` (${n.label})` : "", n.line);

const ANSWER: Record<Answer["kind"], string> = { returned: "Answers", sent: "Sends", stopped: say("flow-tree.stops-here"), error: say("flow-tree.fails") };
function AnswerRow({ a, path }: { a: Answer; path: string }) {
  const code = a.text.replace(/^Returns /, "");
  return <Place path={path} start={a.line} end={a.line} title={<><span>{ANSWER[a.kind] ?? a.kind}{a.status && say("flow-tree.with", a.status)}</span><code className="line-clamp-2 text-xs font-normal break-all text-muted">{code}</code></>} below={a.when.length > 0 && <Only when={a.when} />} aside={<Sure certainty={a.certainty} quiet />} />;
}

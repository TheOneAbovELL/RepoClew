"use client";
import { rich, say } from "@/lib/say";
import { Empty, ErrorState, SkeletonText, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { symbolProps } from "@/components/ui/symbol-menu";
import { plural, where } from "@/lib/format";
import { useRepoData } from "@/lib/hooks";
import type { Behaviour, Effect, EffectKind, FileData, Guard, Raise, SymbolRef } from "@/lib/types";
import { baseName } from "@/lib/tree";
import type { Selection } from "@/lib/selection";
import { IS_FUNCTION, IS_TYPE, subjectOf } from "./scope";
import { Block, More, Name, Only, Place, SymbolRow, Waiting } from "./shared";

const EFFECT: Record<EffectKind, string> = { database: "Database", network: "Network", file: "Files", process: say("behaviour.other-programs"), state: say("behaviour.what-it-keeps"), output: say("behaviour.output-and-logs"), time: "Time", random: "Chance" };
const ORDER = Object.keys(EFFECT) as EffectKind[];
/** “What happens: the code”. The first half is left out where the heading says the same. */
function EffectTitle({ e }: { e: Effect }) {
  const cut = e.text.indexOf(": "), said = cut > 0 ? e.text.slice(0, cut) : e.text, code = cut > 0 ? e.text.slice(cut + 2) : "";
  const plain = !/^(Uses the database|Uses files|Uses the network|Writes to the output or a log|Depends on the time|Depends on chance)$/.test(said);
  return <>{(plain || !code) && <span className="block text-[0.8125rem] font-normal">{said}</span>}{code && <code className="line-clamp-2 text-xs font-normal break-all">{code}</code>}</>;
}

export function BehaviourPanel({ repo, file, selection }: { repo: string; file: FileData | undefined; selection: Selection | null }) {
  const subject = file && selection?.path === file.path ? subjectOf(file.symbols, selection) : null;
  const q = useRepoData<Behaviour>(repo, `behaviour/${subject?.id}`, undefined, { enabled: !!subject }), d = q.data;
  if (!subject) {
    const own = (file?.symbols ?? []).filter((s) => IS_FUNCTION.test(s.kind) || IS_TYPE.test(s.kind));
    if (!file) return <Waiting lines={6} />;
    if (!own.length) return <Empty className="px-5" title={say("behaviour.nothing-here-runs")}>{say("behaviour.this-file-defines-no-functions-or")}</Empty>;
    return <Block title={say("behaviour.choose-a-function-or-type-to")}><More items={own} first={14}>{(s) => <Place key={s.id} symbol={{ ...s, path: file.path }} path={file.path} start={s.start} end={s.end} title={s.name} note={s.kind} text={s.summary} />}</More></Block>;
  }
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-4"><SkeletonText lines={8} /></div>;
  const kinds = ORDER.filter((k) => d.effects.some((e) => e.kind === k)), type = IS_TYPE.test(d.symbol.kind), path = d.symbol.path;
  const changes = d.changes.filter((c) => !d.effects.some((e) => e.kind === "state" && e.path === path && e.line === c.line));
  const quiet = !d.effects.length && !d.raises.length && !d.changes.length;
  return (
    <div data-testid="behaviour-panel" data-symbol-id={d.symbol.id}>
      <section className="px-5 py-4">
        <h2 className="text-sm font-medium break-all" {...symbolProps(d.symbol)}>{d.symbol.name}</h2>
        <p className="mt-1 text-[0.8125rem] text-muted">{quiet ? say("behaviour.no-effect-on-anything-outside-it") : headline(d, kinds)}</p>
      </section>
      {d.guards.length > 0 && <Block title={say("behaviour.runs-before-it")} testid="behaviour-guards"><Guards list={d.guards} /></Block>}
      {type && <TypeParts d={d} path={path} />}
      {d.requires.length > 0 && <Block title={say("behaviour.what-must-hold")} testid="behaviour-requires"><Lines list={d.requires} path={path} /></Block>}
      {kinds.length > 0 && (
        <Block title={say("behaviour.what-it-does-to-the-world")} testid="behaviour-effects">
          <div className="grid gap-3">{kinds.map((k) => (
            <section key={k} data-kind={k}><h4 className="mb-0.5 text-xs text-faint">{EFFECT[k]}</h4>
              <More items={d.effects.filter((e) => e.kind === k)} first={4}>{(e, i) => (
                <Place key={i} path={e.path} start={e.line} end={e.line} title={<EffectTitle e={e} />} note={`${where(e.path, e.line)}`} aside={<Sure certainty={e.certainty} />}
                  below={(e.through.length > 0 || !!e.when?.length) && <><Through steps={e.through} /><Only when={e.when ?? []} /></>} />
              )}</More>
            </section>
          ))}</div>
        </Block>
      )}
      {d.raises.length > 0 && <Block title={say("behaviour.errors-and-where-they-end-up")} testid="behaviour-errors"><More items={d.raises} first={5}>{(r, i) => <RaiseRow key={i} r={r} own={d.symbol.id} />}</More></Block>}
      {changes.length > 0 && <Block title={say("behaviour.what-it-changes")} testid="behaviour-changes"><Lines list={changes.map((c) => ({ code: c.name, text: CHANGED[c.what ?? ""] ?? "", line: c.line }))} path={path} /></Block>}
      {d.ensures.length > 0 && <Block title={say("behaviour.what-it-gives-back")} testid="behaviour-ensures"><Lines list={d.ensures} path={path} /></Block>}
      {d.tests.length > 0 && <Block title={say("behaviour.tests-that-run-it")} testid="behaviour-tests"><More items={d.tests} first={5}>{(s) => <SymbolRow key={s.id} symbol={{ ...s, summary: "" }} />}</More></Block>}
      <Limits list={[...d.limits, ...(d.truncated ? [say("behaviour.there-is-more-than-can-be")] : [])]} />
    </div>
  );
}

const CHANGED: Record<string, string> = { field: ", a field", argument: say("behaviour.which-the-caller-passed-in"), outside: say("behaviour.which-other-functions-share") };

function headline(d: Behaviour, kinds: EffectKind[]): string {
  const out = d.raises.filter((r) => r.escapes).length;
  const parts = [kinds.length && `touches ${list(kinds.map((k) => ({ database: "the database", network: "the network", file: "files", process: "other programs", state: say("behaviour.state-that-is-kept"), output: say("behaviour.the-output-or-a-log"), time: "the clock", random: "random values" })[k]))}`, out && say("behaviour.can-leave-with", plural(out, "error"))].filter(Boolean) as string[];
  return parts.length ? `It ${list(parts)}.` : say("behaviour.its-errors-are-all-handled-on");
}
const list = (x: string[]) => (x.length < 2 ? x.join("") : say("behaviour.and", x.slice(0, -1).join(", "), x.at(-1)));

export function Limits({ list: all }: { list: string[] | undefined }) {
  if (!all?.length) return null;
  return <details className="border-t border-line px-5 py-3 text-xs text-muted"><summary className="w-fit rounded-sm hover:text-text">{say("behaviour.what-this-cannot-show")}</summary><ul className="mt-2 grid gap-1.5">{all.map((t, i) => <li key={i}><Inline text={t} /></li>)}</ul></details>;
}

const Through = ({ steps }: { steps: SymbolRef[] }) => steps.length > 0 && <span className="block">{rich("behaviour.through", steps.map((s, i) => <span key={s.id}>{i > 0 && say("behaviour.then")}<Name symbol={s} /></span>))}</span>;
const Lines = ({ list: all, path }: { list: { text: string; line: number; code?: string }[]; path: string }) => <More items={all}>{(x, i) => <Place key={i} path={path} start={x.line} end={x.line} title={<span className="font-normal break-words">{x.code ? <code className="ic">{x.code}</code> : null}{x.text}</span>} note={say("behaviour.line", x.line)} />}</More>;

export const Guards = ({ list: all, quiet }: { list: Guard[]; quiet?: boolean }) => (
  <ol className="grid gap-0.5">{all.map((g, i) => <li key={i} className="grid grid-cols-[1.25rem_1fr]"><span className="pt-1 text-xs text-faint tabular-nums">{i + 1}</span>
    <Place symbol={g.symbol} path={g.symbol.path ?? g.path} start={g.symbol.start ?? g.line} end={g.symbol.end ?? g.line} title={g.name} note={g.how} text={g.text === g.name ? undefined : g.text} aside={<Sure certainty={g.certainty} quiet={quiet} />} /></li>)}</ol>
);

/** One kind of error: where it starts, when, and what becomes of it. */
export function RaiseRow({ r, own, quiet }: { r: Raise; own?: number; quiet?: boolean }) {
  const by = r.handled_by, at = r.raised_in;
  return (
    <Place path={r.path} start={r.line} end={r.line} title={<span className="font-mono text-xs">{/^an error/.test(r.type) ? <span className="font-sans">{say("behaviour.an-error-of-unknown-type")}</span> : r.type}</span>} aside={<Sure certainty={r.certainty} quiet={quiet} />}
      note={`${at.name && at.id !== own ? `in ${at.name}, ` : ""}${where(r.path, r.line)}`}
      below={<><Only when={r.when} />
        <span className="block">{!by ? (r.escapes ? say("behaviour.leaves-it-no-handler-was-found") : say("behaviour.does-not-leave-it")) : <>{r.escapes ? say("behaviour.leaves-it-turned-into-an-answer") : say("behaviour.caught-by")}{by.path ? <Name symbol={{ ...by.symbol, name: by.name, path: by.path, start: by.line, end: by.line }}>{by.name}</Name> : by.name}{by.line ? ` at ${where(by.path, by.line)}` : ""}</>}</span></>} />
  );
}

function TypeParts({ d, path }: { d: Behaviour; path: string }) {
  return (
    <>
      {!!d.fields?.length && <Block title={say("behaviour.what-it-holds")} testid="behaviour-fields"><More items={d.fields} first={8}>{(f) => <Place key={f.name} path={path} start={f.line} end={f.line} title={<span className="font-mono text-xs font-normal">{f.name}{f.type && <span className="text-faint">: {f.type}</span>}</span>} note={f.set_in && say("behaviour.set-in-line", f.set_in, f.line)} />}</More></Block>}
      {!!d.composition?.length && <Block title={say("behaviour.made-of")} testid="behaviour-composition"><More items={d.composition}>{(c, i) => <Place key={i} symbol={c.symbol} path={c.symbol.path} start={c.symbol.start} end={c.symbol.end} title={c.symbol.name} note={`${c.field} · ${c.symbol.path}`} text={c.text} aside={<Sure certainty={c.certainty} />} />}</More></Block>}
      {!!d.builds_on?.length && <Block title={say("behaviour.builds-on")}><More items={d.builds_on}>{(s) => <SymbolRow key={s.id} symbol={s} />}</More></Block>}
      {d.implementations.length > 0 && <Block title={say("behaviour.built-on-it-or-implements-it")} testid="behaviour-implementations"><More items={d.implementations}>{(s) => <SymbolRow key={s.id} symbol={s} />}</More></Block>}
      {!!d.overrides?.length && <Block title={say("behaviour.replaces-from-what-it-builds-on")}><More items={d.overrides}>{(o) => <Place key={o.name} path={path} start={o.line} end={o.line} title={o.name} note={say("behaviour.instead-of-the-one-in", o.symbol.path)} aside={<Sure certainty={o.certainty} />} />}</More></Block>}
      {!!d.lifecycle?.length && <Block title={say("behaviour.its-life-from-start-to-end")} testid="behaviour-lifecycle"><More items={d.lifecycle}>{(s, i) => <Place key={i} path={path} start={s.line} end={s.line} title={s.name} note={STAGE[s.stage] ?? s.stage} text={s.text} />}</More></Block>}
      {!!d.created_by?.length && <Block title={say("behaviour.who-creates-it")} testid="behaviour-created-by"><More items={[...d.created_by].sort((a, b) => Number(a.test) - Number(b.test))}>{(c, i) => <Place key={i} symbol={c.symbol} path={c.path} start={c.line} end={c.line} title={c.symbol.name ?? baseName(c.path)} note={`${c.test ? "test · " : ""}${where(c.path, c.line)}`} aside={<Sure certainty={c.certainty} />} />}</More></Block>}
      {d.members.length > 0 && <Block title={plural(d.members.length, "member")}><More items={d.members} first={5}>{(m) => <Place key={m.id} symbol={{ ...m, path, start: m.line }} path={path} start={m.line} end={m.line} title={m.name} note={m.kind} text={m.summary} />}</More></Block>}
    </>
  );
}
const STAGE: Record<string, string> = { start: say("behaviour.when-it-is-created"), use: say("behaviour.while-it-is-used"), end: say("behaviour.when-it-ends"), stop: say("behaviour.when-it-ends"), enter: say("behaviour.when-it-is-entered"), exit: say("behaviour.when-it-is-left") };

"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Button, Empty, ErrorState, Field, IconButton, Input, SkeletonText, Sure } from "@/components/ui/basic";
import { Dialog, toastError } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { cx } from "@/lib/cx";
import { ago, num, plural, where } from "@/lib/format";
import { useRepoData, useRole } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { CheckedRule, Rule, Rules } from "@/lib/types";

const STATE: Record<CheckedRule["state"], [string, string]> = { broken: ["Broken", "text-danger"], "maybe broken": ["Probably broken", "text-text"], kept: ["Kept", "text-ok"], "no files": ["No file fits", "text-muted"] };
const plain = ({ kind, from, to, why, tests }: Rule): Rule => ({ kind, from, to, why, tests });
const Said = ({ r }: { r: Rule }) => { const code = (x: string) => <code key={x} className="ic">{x}</code>, list = r.to.flatMap((x, i) => [i ? (i === r.to.length - 1 ? " or " : ", ") : "", code(x)]); return r.kind === "never" ? <>{code(r.from)} must not rely on {list}</> : r.kind === "only" ? (r.to.length ? <>{code(r.from)} may rely only on itself and {list}</> : <>{code(r.from)} must not rely on any other part</>) : <>Files in {code(r.from)} must not rely on each other in a circle</>; };

/** Rules that people wrote, and the lines that break them in this version. */
export function RulesView({ repo }: { repo: string }) {
  const q = useRepoData<Rules>(repo, "rules"), client = useQueryClient(), role = useRole(repo), may = role === "owner" || role === "editor", [editing, setEditing] = useState<number | null>(null), [busy, setBusy] = useState(false), d = q.data;
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-6"><SkeletonText lines={6} /></div>;
  const save = async (rules: Rule[]) => { setBusy(true); try { client.setQueryData(["repo", repo, "rules", {}], await api.put<Rules>(`/repositories/${repo}/rules`, { rules })); await client.invalidateQueries({ queryKey: ["repo", repo, "rules"] }); setEditing(null); } finally { setBusy(false); } };
  const all = d.rules.map(plain);
  return (
    <div data-testid="rules" className="min-h-0 flex-1 overflow-y-auto border-line bg-bg p-5 md:mx-2 md:mb-2 md:rounded-xl md:border md:p-8">
      <div className="max-w-3xl">
        <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-base font-semibold">Which part may rely on which</h2><p className="mt-1 max-w-prose text-muted">{d.rules.length ? <>{d.broken ? `${plural(d.broken, "rule")} of ${num(d.rules.length)} ${d.broken === 1 ? "is" : "are"} broken in this version.` : "No rule is proven to be broken in this version."}{d.updated_at && ` Last changed by ${d.author}, ${ago(d.updated_at)}.`}</> : "Write down how the parts should depend on each other. Every new version is then checked against it."}</p></div>
          {may && d.rules.length > 0 && <Button onClick={() => setEditing(all.length)} data-testid="rule-add"><Plus className="size-4" />Add a rule</Button>}</div>
        {!d.rules.length && <Empty title="No rules yet" action={may ? <Button variant="primary" onClick={() => setEditing(0)} data-testid="rule-add">Write the first rule</Button> : undefined}>For example: pages must not use the database directly.</Empty>}
        <ul className="mt-6 divide-y divide-line border-y border-line empty:hidden">{d.rules.map((r, i) => (
          <li key={i} data-testid="rule" data-state={r.state} className="py-4">
            <div className="flex items-start gap-3"><div className="min-w-0 flex-1"><p className="leading-relaxed"><Said r={r} /></p>{r.why && <p className="mt-0.5 text-[0.8125rem] text-muted">{r.why}</p>}
              <p className="mt-1 text-xs"><span className={cx("font-medium", STATE[r.state][1])}>{STATE[r.state][0]}</span><span className="text-faint">{r.total > 0 ? `: ${plural(r.total, "place")}, ${num(r.verified)} proven` : r.state === "kept" ? `, checked for ${plural(r.files, "file")}` : ". Has the folder been renamed?"}{r.tests && ". Tests count too"}</span></p></div>
              {may && <span className="flex"><IconButton label="Change this rule" onClick={() => setEditing(i)}><Pencil className="size-3.5" /></IconButton><IconButton label="Delete this rule" disabled={busy} onClick={() => void save(all.filter((_, x) => x !== i)).catch(toastError)}><Trash2 className="size-3.5" /></IconButton></span>}</div>
            {r.places.length > 0 && <ul className="mt-2.5 grid gap-1.5">{r.places.slice(0, 12).map((p, x) => <li key={x}><Link href={codeHref(repo, p.path, p.line)} className="block rounded-md border border-line bg-panel px-3 py-1.5 hover:border-line-strong"><code className="block truncate text-xs">{p.text}</code><span className="flex flex-wrap items-center gap-x-3 text-2xs text-faint">{where(p.path, p.line)}<span>leads to {p.to}</span>{p.certainty === "inferred" && <Sure certainty="inferred" />}</span></Link></li>)}{r.total > 12 && <li className="text-xs text-faint">The surest {num(Math.min(12, r.places.length))} of {num(r.total)} places</li>}</ul>}
          </li>))}</ul>
        {d.limits.map((x) => <p key={x} className="mt-4 text-xs text-faint">{x}</p>)}
      </div>
      <Dialog open={editing !== null} onOpenChange={(o) => { if (!o) setEditing(null); }} title={editing !== null && all[editing] ? "Change the rule" : "A new rule"} description="A folder stands for everything in it. * is a part of a name, ** any folders.">{editing !== null && <Editor rule={all[editing]} busy={busy} save={(r) => save(Object.assign([...all], { [editing]: r }))} />}</Dialog>
    </div>
  );
}

function Editor({ rule, busy, save }: { rule?: Rule; busy: boolean; save: (r: Rule) => Promise<void> }) {
  const [kind, setKind] = useState<Rule["kind"]>(rule?.kind ?? "never"), [error, setError] = useState("");
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget), get = (k: string) => String(f.get(k) ?? "").trim();
    setError("");
    try { await save({ kind, from: get("from"), to: kind === "no-circles" ? [] : get("to").split(/[\n,]/).map((x) => x.trim()).filter(Boolean), why: get("why"), tests: f.get("tests") === "on" }); } catch (x) { setError(message(x)); }
  };
  return (
    <form className="grid gap-4" onSubmit={(e) => void submit(e)}>
      <Field label="Kind" htmlFor="rule-kind"><select id="rule-kind" value={kind} onChange={(e) => setKind(e.target.value as Rule["kind"])} className="h-9 rounded-md border border-line-strong/60 bg-bg px-2"><option value="never">One part must not rely on another</option><option value="only">A part may rely only on certain others</option><option value="no-circles">No circles inside a part</option></select></Field>
      <Field label="The part" htmlFor="rule-from"><Input id="rule-from" name="from" required maxLength={300} defaultValue={rule?.from} placeholder="web/pages" data-testid="rule-from" /></Field>
      {kind !== "no-circles" && <Field label={kind === "never" ? "Must not rely on" : "May rely on"} htmlFor="rule-to" hint="Several are separated by commas."><Input id="rule-to" name="to" required={kind === "never"} defaultValue={rule?.to.join(", ")} placeholder="server/database" data-testid="rule-to" /></Field>}
      <Field label="Why" htmlFor="rule-why" hint="Whoever breaks it reads this."><Input id="rule-why" name="why" maxLength={500} defaultValue={rule?.why} /></Field>
      <label className="flex items-center gap-2 text-[0.8125rem]"><input type="checkbox" name="tests" defaultChecked={rule?.tests} className="accent-[var(--accent)]" />Check tests too</label>
      {error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}
      <Button type="submit" variant="primary" busy={busy} className="w-fit" data-testid="rule-save">Keep this rule</Button>
    </form>
  );
}

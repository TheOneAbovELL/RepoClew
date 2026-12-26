"use client";
import { rich, say } from "@/lib/say";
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

const STATE: Record<CheckedRule["state"], [string, string]> = { broken: ["Broken", "text-danger"], "maybe broken": [say("rules.probably-broken"), "text-text"], kept: ["Kept", "text-ok"], "no files": [say("rules.no-file-fits"), "text-muted"] };
const plain = ({ kind, from, to, why, tests }: Rule): Rule => ({ kind, from, to, why, tests });
const Said = ({ r }: { r: Rule }) => { const code = (x: string) => <code key={x} className="ic">{x}</code>, list = r.to.flatMap((x, i) => [i ? (i === r.to.length - 1 ? " or " : ", ") : "", code(x)]); return r.kind === "never" ? <>{rich("rules.must-not-rely-on", code(r.from), list)}</> : r.kind === "only" ? (r.to.length ? <>{rich("rules.may-rely-only-on-itself-and", code(r.from), list)}</> : <>{rich("rules.must-not-rely-on-any-other", code(r.from))}</>) : <>{rich("rules.files-in-must-not-rely-on", code(r.from))}</>; };

/** Rules that people wrote, and the lines that break them in this version. */
export function RulesView({ repo }: { repo: string }) {
  const q = useRepoData<Rules>(repo, "rules"), client = useQueryClient(), role = useRole(repo), may = role === "owner" || role === "editor", [editing, setEditing] = useState<number | null>(null), [busy, setBusy] = useState(false), d = q.data;
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="p-6"><SkeletonText lines={6} /></div>;
  const save = async (rules: Rule[]) => { setBusy(true); try { client.setQueryData(["repo", repo, "rules", {}], await api.put<Rules>(`/repositories/${repo}/rules`, { rules })); await client.invalidateQueries({ queryKey: ["repo", repo, "rules"] }); setEditing(null); } finally { setBusy(false); } };
  const all = d.rules.map(plain);
  return (
    <div data-testid="rules" className="min-h-0 flex-1 overflow-y-auto border-line bg-bg p-5 md:mx-2 md:mb-2 md:rounded-xl md:border md:p-8">
      <div className="mx-auto max-w-3xl min-[1600px]:max-w-5xl">
        <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-base font-semibold">{say("rules.which-part-may-rely-on-which")}</h2><p className="mt-1 max-w-prose text-muted">{d.rules.length ? <>{d.broken ? say("rules.of-broken-in-this-version", plural(d.broken, "rule"), num(d.rules.length), d.broken === 1 ? "is" : "are") : say("rules.no-rule-is-proven-to-be")}{d.updated_at && say("rules.last-changed-by", d.author, ago(d.updated_at))}</> : say("rules.write-down-how-the-parts-should")}</p></div>
          {may && d.rules.length > 0 && <Button onClick={() => setEditing(all.length)} data-testid="rule-add"><Plus className="size-4" />{say("rules.add-a-rule")}</Button>}</div>
        {!d.rules.length && <Empty title={say("rules.no-rules-yet")} action={may ? <Button variant="primary" onClick={() => setEditing(0)} data-testid="rule-add">{say("rules.write-the-first-rule")}</Button> : undefined}>{say("rules.for-example-pages-must-not-use")}</Empty>}
        <ul className="mt-6 divide-y divide-line border-y border-line empty:hidden">{d.rules.map((r, i) => (
          <li key={i} data-testid="rule" data-state={r.state} className="py-4">
            <div className="flex items-start gap-3"><div className="min-w-0 flex-1"><p className="leading-relaxed"><Said r={r} /></p>{r.why && <p className="mt-0.5 text-[0.8125rem] text-muted">{r.why}</p>}
              <p className="mt-1 text-xs"><span className={cx("font-medium", STATE[r.state][1])}>{STATE[r.state][0]}</span><span className="text-faint">{r.total > 0 ? say("rules.proven", plural(r.total, "place"), num(r.verified)) : r.state === "kept" ? say("rules.checked-for", plural(r.files, "file")) : say("rules.has-the-folder-been-renamed")}{r.tests && say("rules.tests-count-too")}</span></p></div>
              {may && <span className="flex"><IconButton label={say("rules.change-this-rule")} onClick={() => setEditing(i)}><Pencil className="size-3.5" /></IconButton><IconButton label={say("rules.delete-this-rule")} disabled={busy} onClick={() => void save(all.filter((_, x) => x !== i)).catch(toastError)}><Trash2 className="size-3.5" /></IconButton></span>}</div>
            {r.places.length > 0 && <ul className="mt-2.5 grid gap-1.5 min-[1600px]:grid-cols-2">{r.places.slice(0, 12).map((p, x) => <li key={x}><Link href={codeHref(repo, p.path, p.line)} className="block rounded-md border border-line bg-panel px-3 py-1.5 hover:border-line-strong"><code className="block truncate text-xs">{p.text}</code><span className="flex flex-wrap items-center gap-x-3 text-2xs text-faint">{where(p.path, p.line)}<span>{rich("rules.leads-to", p.to)}</span>{p.certainty === "inferred" && <Sure certainty="inferred" />}</span></Link></li>)}{r.total > 12 && <li className="text-xs text-faint">{rich("rules.the-surest-of-places", num(Math.min(12, r.places.length)), num(r.total))}</li>}</ul>}
          </li>))}</ul>
        {d.limits.map((x) => <p key={x} className="mt-4 text-xs text-faint">{x}</p>)}
      </div>
      <Dialog open={editing !== null} onOpenChange={(o) => { if (!o) setEditing(null); }} title={editing !== null && all[editing] ? say("rules.change-the-rule") : say("rules.a-new-rule")} description={say("rules.a-folder-stands-for-everything-in")}>{editing !== null && <Editor rule={all[editing]} busy={busy} save={(r) => save(Object.assign([...all], { [editing]: r }))} />}</Dialog>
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
      <Field label={say("rules.kind")} htmlFor="rule-kind"><select id="rule-kind" value={kind} onChange={(e) => setKind(e.target.value as Rule["kind"])} className="h-9 rounded-md border border-line-strong/60 bg-bg px-2"><option value="never">{say("rules.one-part-must-not-rely-on")}</option><option value="only">{say("rules.a-part-may-rely-only-on")}</option><option value="no-circles">{say("rules.no-circles-inside-a-part")}</option></select></Field>
      <Field label={say("rules.the-part")} htmlFor="rule-from"><Input id="rule-from" name="from" required maxLength={300} defaultValue={rule?.from} placeholder="web/pages" data-testid="rule-from" /></Field>
      {kind !== "no-circles" && <Field label={kind === "never" ? say("rules.must-not-rely-on-2") : say("rules.may-rely-on")} htmlFor="rule-to" hint={say("rules.several-are-separated-by-commas")}><Input id="rule-to" name="to" required={kind === "never"} defaultValue={rule?.to.join(", ")} placeholder="server/database" data-testid="rule-to" /></Field>}
      <Field label={say("rules.why")} htmlFor="rule-why" hint={say("rules.whoever-breaks-it-reads-this")}><Input id="rule-why" name="why" maxLength={500} defaultValue={rule?.why} /></Field>
      <label className="flex items-center gap-2 text-[0.8125rem]"><input type="checkbox" name="tests" defaultChecked={rule?.tests} className="accent-[var(--accent)]" />{say("rules.check-tests-too")}</label>
      {error && <p role="alert" className="text-[0.8125rem] text-danger">{error}</p>}
      <Button type="submit" variant="primary" busy={busy} className="w-fit" data-testid="rule-save">{say("rules.keep-this-rule")}</Button>
    </form>
  );
}

"use client";
import { rich, say } from "@/lib/say";
import { Copy, Download } from "lucide-react";
import { useState } from "react";
import { Button, Field, Input, Sure } from "@/components/ui/basic";
import { copyText, Dialog } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { cx } from "@/lib/cx";
import { save } from "@/lib/draw-map";
import { num, plural } from "@/lib/format";
import type { Rename } from "@/lib/types";
import { openCode } from "@/lib/workspace";

/** What another name would change, and a patch for it. The code itself is never touched: RepoClew only reads. */
export function RenameButton({ repo, id, name }: { repo: string; id: number; name: string }) {
  const [open, setOpen] = useState(false);
  return <><Button size="sm" className="mt-2.5" onClick={() => setOpen(true)} data-testid="rename-open">{say("rename.preview-a-new-name")}</Button><Dialog open={open} onOpenChange={setOpen} title={say("rename.a-new-name-for", name)} description={say("rename.shows-every-place-that-would-change")} wide testid="rename">{open && <Form repo={repo} id={id} name={name} leave={() => setOpen(false)} />}</Dialog></>;
}

function Form({ repo, id, name, leave }: { repo: string; id: number; name: string; leave: () => void }) {
  const [to, setTo] = useState(name), [all, setAll] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(""), [d, setD] = useState<Rename | null>(null);
  const ask = async (everything: boolean) => {
    setBusy(true); setError("");
    try { const r = await api.post<Rename>(`/repositories/${repo}/rename`, { symbol_id: id, name: to.trim(), everything }); setD(r.supported ? r : null); setError(r.supported ? "" : r.reason); setAll(everything); } catch (e) { setD(null); setError(message(e)); } finally { setBusy(false); }
  };
  const go = (path: string, line: number) => { leave(); openCode(path, line); }, old = !!d && d.to !== to.trim(), place = "grid w-full grid-cols-[3rem_1fr_auto] items-start gap-2 px-3 py-1.5 text-left text-xs transition-colors hover:bg-hover";
  return (
    <div className="grid gap-5">
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); void ask(false); }}>
        <div className="min-w-0 flex-1"><Field label={say("rename.new-name")} htmlFor="new-name" error={error}><Input id="new-name" data-testid="rename-name" autoFocus value={to} onChange={(e) => setTo(e.target.value)} spellCheck={false} autoCapitalize={say("rename.none")} maxLength={200} className="font-mono" onFocus={(e) => e.target.select()} /></Field></div>
        <Button type="submit" variant="primary" busy={busy} disabled={!to.trim() || to.trim() === name} className={cx(error && "mb-6")} data-testid="rename-run">{say("rename.show-the-places")}</Button>
      </form>
      {d && <div className={cx("grid gap-5", old && "opacity-50")} data-testid="rename-result">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[0.8125rem]">{rich("rename.in", <span className="font-medium">{rich("rename.proven", plural(d.counts.verified, "place is", "places are"))}</span>, plural(d.counts.files, "file"), d.counts.inferred > 0 && <span className="text-muted">{rich("rename.more-likely", num(d.counts.inferred), d.counts.inferred === 1 ? say("rename.is") : say("rename.are"))}</span>)}</p>
          {d.patch && <div className="flex gap-2"><Button size="sm" onClick={() => void copyText(d.patch, say("rename.the-patch-was-copied"))}><Copy className="size-3.5" />{say("rename.copy-the-patch")}</Button><Button size="sm" variant="primary" data-testid="rename-save" onClick={() => save(`rename-${d.from}-to-${d.to}.patch`, new Blob([d.patch], { type: "text/x-patch" }))}><Download className="size-3.5" />{say("rename.save-the-patch")}</Button></div>}
        </div>
        {d.together.length > 0 && <p className="border-l-2 border-line-strong pl-3 text-[0.8125rem] text-muted">{rich("rename.and-must-keep-the-same-name", plural(d.together.length, say("rename.other-method-overrides-or-is-overridden"), say("rename.other-methods-override-or-are-overridden")))}</p>}
        {d.conflicts.length > 0 && <p role="alert" className="border-l-2 border-danger pl-3 text-[0.8125rem]">{rich("rename.the-name-is-already-used-in", d.to, d.conflicts.map((c, i) => <span key={c.path}>{i > 0 && ", "}<button type="button" onClick={() => go(c.path, c.line)} className="rounded-sm font-mono text-xs underline underline-offset-3">{c.path}</button></span>))}</p>}
        {d.counts.inferred > 0 && <label className="flex cursor-pointer items-start gap-2.5 text-[0.8125rem]"><input type="checkbox" className="mt-0.75 accent-[var(--accent)]" checked={all} disabled={busy || old} onChange={(e) => void ask(e.target.checked)} /><span>{say("rename.put-the-likely-places-into-the")}<span className="block text-xs text-muted">{say("rename.read-them-first-the-source-does")}</span></span></label>}
        <div className="grid gap-3">{d.files.map((f) => <section key={f.path} className="overflow-hidden rounded-lg border border-line"><h3 className="border-b border-line bg-panel px-3 py-2 font-mono text-xs break-all">{f.path}{f.test && <span className="ml-2 font-sans text-faint">{say("rename.test")}</span>}</h3>
          <ul className="divide-y divide-line">{f.edits.map((e) => <li key={e.line} className={cx(!e.in_patch && "opacity-70")}><button type="button" title={e.why} onClick={() => go(f.path, e.line)} className={place}><span className="text-right font-mono text-2xs leading-5 text-faint">{e.line}</span><span className="min-w-0"><code className="block truncate leading-5 text-muted line-through decoration-line-strong">{e.before}</code><code className="block truncate leading-5">{e.after}</code></span><Sure certainty={e.certainty} provenance={e.why} /></button></li>)}</ul></section>)}</div>
        {d.left.length > 0 && <details className="text-[0.8125rem]"><summary className="w-fit cursor-pointer rounded-sm text-muted hover:text-text">{rich("rename.the-same-word-and-left-alone", plural(d.left_total, "place has", "places have"), d.left_total === 1 ? say("rename.is") : say("rename.are"))}</summary><ul className="mt-2 divide-y divide-line rounded-lg border border-line">{d.left.slice(0, 60).map((x) => <li key={`${x.path}:${x.line}`}><button type="button" title={x.why} onClick={() => go(x.path, x.line)} className="block w-full px-3 py-1.5 text-left hover:bg-hover"><span className="block truncate font-mono text-2xs text-faint">{rich("rename.line", x.path, x.line)}</span><code className="block truncate text-xs">{x.text}</code></button></li>)}</ul></details>}
        {d.limits.map((x) => <p key={x} className="text-xs text-faint">{x}</p>)}
      </div>}
    </div>
  );
}

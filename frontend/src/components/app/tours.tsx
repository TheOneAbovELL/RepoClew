"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Footprints, Plus, Trash2, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorState, Field, IconButton, Input, SkeletonText, textareaClass } from "@/components/ui/basic";
import { Confirm, Dialog, toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { plural } from "@/lib/format";
import { useRepoData, useRole } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { lineLabel } from "@/lib/selection";
import { baseName } from "@/lib/tree";
import type { Note, Tour, TourHead } from "@/lib/types";

export const tourHref = (repo: string, id: string) => repoHref("architecture", repo, { view: "map", tour: id });

/** Tours made from the analysis, and those that a person put together from their notes. */
export function Tours({ repo }: { repo: string }) {
  const q = useRepoData<{ tours: TourHead[] }>(repo, "tours"), client = useQueryClient(), [all, setAll] = useState(false), [making, setMaking] = useState(false), [gone, setGone] = useState<TourHead | null>(null), role = useRole(repo);
  const share = async (t: TourHead) => { try { await api.patch(`/repositories/${repo}/tours/${t.id}`, { shared: !t.shared }); await client.invalidateQueries({ queryKey: ["repo", repo, "tours"] }); } catch (e) { toastError(e); } };
  if (q.isError) return <ErrorState title={say("tours.the-tours-could-not-be-loaded")} error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <SkeletonText lines={4} />;
  const list = [...q.data.tours].sort((a, b) => Number(b.id === "start") - Number(a.id === "start") || Number(b.own) - Number(a.own)), shown = all ? list : list.slice(0, 5);
  return (
    <>
      <ul className="divide-y divide-line border-y border-line" data-testid="tours">
        {shown.map((t) => <li key={t.id} className="group relative flex items-start gap-3.5 py-3.5"><Footprints aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
          <div className="min-w-0 flex-1"><Link href={tourHref(repo, t.id)} data-testid="tour-link" className="font-medium after:absolute after:inset-0 hover:underline">{t.title}</Link>{t.text && <p className="mt-0.5 line-clamp-2 text-[0.8125rem] text-muted">{t.text}</p>}</div>
          <span className="shrink-0 pt-0.5 text-xs text-faint">{t.own && (t.mine ? (t.shared ? say("tours.yours-shared") : say("tours.yours")) : `By ${t.author}, `)}{rich("tours.min", plural(t.stops, "stop"), t.minutes)}</span>{t.mine && role && role !== "reader" && <IconButton label={t.shared ? say("tours.keep-to-yourself", t.title) : say("tours.share-with-everybody-in-the-project", t.title)} aria-pressed={!!t.shared} className={t.shared ? "relative z-10 size-6 text-accent" : "relative z-10 size-6"} onClick={() => void share(t)}><Users className="size-3" /></IconButton>}{t.mine && <IconButton label={say("tours.delete", t.title)} className="relative z-10 size-6" onClick={() => setGone(t)}><Trash2 className="size-3" /></IconButton>}</li>)}
      </ul>
      <div className="mt-3 flex flex-wrap gap-2">{list.length > 5 && <Button size="sm" onClick={() => setAll(!all)}>{all ? say("tours.show-fewer") : say("tours.show-all", list.length)}</Button>}<Button size="sm" onClick={() => setMaking(true)} data-testid="tour-make"><Plus className="size-3.5" />{say("tours.make-a-tour-from-your-notes")}</Button></div>
      <Dialog open={making} onOpenChange={setMaking} title={say("tours.make-a-tour")} description={say("tours.your-notes-become-the-stops-in")} wide>{making && <Maker repo={repo} />}</Dialog>
      <Confirm open={!!gone} onOpenChange={(o) => { if (!o) setGone(null); }} title={say("tours.delete-2", gone?.title)} action={say("tours.delete-the-tour")} onConfirm={async () => { await api.del(`/repositories/${repo}/tours/${gone!.id}`); await client.invalidateQueries({ queryKey: ["repo", repo, "tours"] }); setGone(null); }}>{say("tours.your-notes-stay-as-they-are")}</Confirm>
    </>
  );
}

function Maker({ repo }: { repo: string }) {
  const q = useRepoData<Note[]>(repo, "notes"), client = useQueryClient(), router = useRouter(), [picked, setPicked] = useState<string[]>([]), [title, setTitle] = useState(""), [text, setText] = useState(""), [busy, setBusy] = useState(false);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <SkeletonText lines={4} />;
  if (!q.data.length) return <p className="text-[0.8125rem] text-muted">{say("tours.you-have-no-notes-yet-mark")}</p>;
  const by = new Map(q.data.map((n) => [n.id, n])), move = (i: number, to: number) => setPicked((p) => { const next = [...p]; [next[i], next[to]] = [next[to]!, next[i]!]; return next; });
  const row = (n: Note) => <span className="min-w-0 flex-1"><span className="block truncate font-mono text-xs text-muted">{n.path}, {lineLabel(n.start, n.end).toLowerCase()}</span><span className="line-clamp-2 text-[0.8125rem]">{n.text}</span></span>;
  return (
    <form className="grid gap-4" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try {
        const stops = picked.map((id) => { const n = by.get(id)!, first = n.text.trim().split("\n")[0]!; return { title: first.length <= 80 ? first : baseName(n.path), text: n.text.slice(0, 2000), path: n.path, line: n.start, end: n.end }; });
        const made = await api.post<Tour>(`/repositories/${repo}/tours`, { title: title.trim(), text: text.trim(), stops });
        await client.invalidateQueries({ queryKey: ["repo", repo, "tours"] });
        router.push(tourHref(repo, String(made.id)));
      } catch (err) { toastError(err); setBusy(false); }
    }}>
      <Field label={say("tours.title")} htmlFor="tour-name"><Input id="tour-name" value={title} maxLength={120} required onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label={say("tours.what-it-is-about")} htmlFor="tour-about"><textarea id="tour-about" rows={2} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} className={textareaClass} /></Field>
      {picked.length > 0 && <div><h3 className="mb-1 text-xs font-medium text-faint">{say("tours.stops")}</h3><ol className="divide-y divide-line border-y border-line">{picked.map((id, i) => <li key={id} className="flex items-center gap-2 py-2"><span className="w-5 text-xs text-faint tabular-nums">{i + 1}</span>{row(by.get(id)!)}<IconButton label={say("tours.earlier")} className="size-6" disabled={i === 0} onClick={() => move(i, i - 1)}><ArrowUp className="size-3" /></IconButton><IconButton label={say("tours.later")} className="size-6" disabled={i === picked.length - 1} onClick={() => move(i, i + 1)}><ArrowDown className="size-3" /></IconButton></li>)}</ol></div>}
      <fieldset><legend className="mb-1 text-xs font-medium text-faint">{say("tours.your-notes")}</legend><ul className="max-h-64 overflow-y-auto">{q.data.map((n) => <li key={n.id}><label className="flex cursor-pointer items-start gap-2.5 rounded-md px-2 py-2 hover:bg-hover"><input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={picked.includes(n.id)} disabled={!picked.includes(n.id) && picked.length >= 40} onChange={() => setPicked((p) => (p.includes(n.id) ? p.filter((x) => x !== n.id) : [...p, n.id]))} />{row(n)}</label></li>)}</ul></fieldset>
      <div className="flex justify-end"><Button type="submit" variant="primary" busy={busy} disabled={!title.trim() || !picked.length}>{say("tours.save-and-start-it")}</Button></div>
    </form>
  );
}

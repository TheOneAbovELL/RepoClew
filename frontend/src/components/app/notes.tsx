"use client";
import { say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { Pencil, Trash2, Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorState, IconButton, SkeletonText, textareaClass } from "@/components/ui/basic";
import { toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useRepoData, useRole } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import { lineLabel } from "@/lib/selection";
import type { Note } from "@/lib/types";

export function Notes({ repo, path, at }: { repo: string; path?: string; at?: { path: string; start: number; end: number } | null }) {
  const q = useRepoData<Note[]>(repo, "notes"), client = useQueryClient(), role = useRole(repo);
  const [text, setText] = useState(""), [editing, setEditing] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["repo", repo, "notes"] });
  const run = async (f: () => Promise<unknown>) => { setBusy(true); try { await f(); await refresh(); return true; } catch (e) { toastError(e); return false; } finally { setBusy(false); } };
  const list = (q.data ?? []).filter((n) => !path || n.path === path);
  return (
    <div className="grid gap-3">
      {at && (
        <form className="grid gap-2" onSubmit={async (e) => { e.preventDefault(); if (text.trim() && (await run(() => api.post(`/repositories/${repo}/notes`, { ...at, text: text.trim() })))) setText(""); }}>
          <textarea data-testid="note-input" aria-label={say("notes.note-on", lineLabel(at.start, at.end).toLowerCase())} placeholder={say("notes.a-note-on-for-yourself", lineLabel(at.start, at.end).toLowerCase())} rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} className={textareaClass} />
          {text.trim() && <Button size="sm" type="submit" busy={busy} className="w-fit" data-testid="note-save">{say("notes.save-note")}</Button>}
        </form>
      )}
      {q.isError ? <ErrorState title={say("notes.your-notes-could-not-be-loaded")} error={q.error} onRetry={() => void q.refetch()} /> : !q.data ? <SkeletonText lines={2} /> : list.length === 0 ? <p className="text-[0.8125rem] text-muted">{path ? say("notes.no-notes-on-this-file-yet") : say("notes.notes-you-write-in-the-workspace")}</p> : (
        <ul className="grid gap-3">
          {list.map((n) => (
            <li key={n.id} data-testid="note" className="border-l-2 border-line-strong pl-3">
              <Link href={codeHref(repo, n.path, n.start, n.end)} className="block truncate rounded-sm font-mono text-xs text-muted hover:text-text">{path ? "" : `${n.path}, `}{lineLabel(n.start, n.end)}{n.snippet && `: ${n.snippet}`}</Link>
              {editing === n.id ? (
                <form className="mt-1 grid gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.patch(`/repositories/${repo}/notes/${n.id}`, { text: String(new FormData(e.target as HTMLFormElement).get("text")) }))) setEditing(null); }}>
                  <textarea name="text" aria-label={say("notes.note")} autoFocus defaultValue={n.text} rows={3} maxLength={4000} className={textareaClass} /><div className="flex gap-2"><Button size="sm" type="submit" busy={busy}>{say("notes.save")}</Button><Button size="sm" variant="ghost" onClick={() => setEditing(null)}>{say("notes.cancel")}</Button></div>
                </form>
              ) : (
                <div className="flex items-start gap-1"><p className="min-w-0 flex-1 text-[0.8125rem] break-words whitespace-pre-wrap">{n.text}<span className="ml-2 text-2xs text-faint">{!n.mine && `${n.author}, `}{ago(n.created_at)}{n.mine && n.shared && say("notes.shared")}</span></p>
                  {n.mine && <>{role && role !== "reader" && <IconButton label={n.shared ? say("notes.keep-this-note-to-yourself") : say("notes.share-with-everybody-in-the-project")} aria-pressed={n.shared} data-testid="note-share" className={n.shared ? "size-6 text-accent" : "size-6"} disabled={busy} onClick={() => void run(() => api.patch(`/repositories/${repo}/notes/${n.id}`, { shared: !n.shared }))}><Users className="size-3" /></IconButton>}<IconButton label={say("notes.edit-note")} className="size-6" onClick={() => setEditing(n.id)}><Pencil className="size-3" /></IconButton><IconButton label={say("notes.delete-note")} className="size-6" disabled={busy} onClick={() => void run(() => api.del(`/repositories/${repo}/notes/${n.id}`))}><Trash2 className="size-3" /></IconButton></>}</div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

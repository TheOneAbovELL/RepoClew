"use client";
import { say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { Check, Minus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, ButtonLink } from "@/components/ui/basic";
import { PAGE_ICON } from "@/components/ui/glyph";
import { Confirm, toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { wasCancelled } from "@/lib/format";
import { useStatus } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import type { Job, Repo } from "@/lib/types";

const STAGES = [["queued", say("index-progress.waiting-for-a-worker")], ["download", say("index-progress.downloading-from-github")], ["read", say("index-progress.reading-files")], ["parse", say("index-progress.parsing-code")], ["link", say("index-progress.connecting-files-functions-and-requests")], ["store", say("index-progress.saving-the-index")], ["search", say("index-progress.preparing-search")]] as const;

/** What a first import is for, said while it runs. */
const READY = [["learn", say("index-progress.learn-it-from-zero"), say("index-progress.the-project-in-plain-words-and")], ["architecture", say("index-progress.see-how-it-is-built"), say("index-progress.a-map-of-its-parts-and")], ["workspace", say("index-progress.read-the-code"), say("index-progress.what-each-part-does-and-answers")]] as const;

const PATIENCE = 20_000;
/** True once this page has seen the job wait for a worker for a while. Timed here, so a wrong clock cannot trigger it. */
function useStuck(job: Job): boolean {
  const waiting = job.status === "queued", [stuck, setStuck] = useState("");
  useEffect(() => {
    if (!waiting) return;
    const t = setTimeout(() => setStuck(job.id), PATIENCE);
    return () => { clearTimeout(t); setStuck(""); };
  }, [waiting, job.id]);
  return waiting && stuck === job.id;
}

/** The stages that the server reports. Nothing here moves unless the job does. */
export function IndexProgress({ job, repo, usable }: { usable?: boolean; job: Job; repo: Pick<Repo, "id" | "source" | "version"> }) {
  const client = useQueryClient(), [busy, setBusy] = useState(false), stuck = useStuck(job), [asking, setAsking] = useState(false);
  const act = async (what: "retry" | "cancel") => {
    setBusy(true);
    try { await api.post(`/repositories/${repo.id}/${what}`); } catch (e) { toastError(e); }
    await client.invalidateQueries({ queryKey: ["repo", repo.id, "info"] });
    await client.resetQueries({ queryKey: ["status", repo.id] });
    setBusy(false);
  };
  // An earlier version stays, so stopping an update loses nothing and needs no question.
  const stop = () => (repo.version ? void act("cancel") : setAsking(true));
  const cancelled = wasCancelled(job), lost = useStatus(repo.id, false).isError; // Only looks at what the page around it asks for.
  const stages = STAGES.filter(([id]) => id !== "download" || repo.source === "github");
  const at = Math.max(0, stages.findIndex(([id]) => id === job.stage)), failed = job.status === "failed";
  const side = !repo.version && !failed && !cancelled; // Only for a first import: with a version there is a page full of it.
  return (
    <div data-testid="index-progress" data-status={job.status} data-stage={job.stage} className={cx(side && "grid gap-10 lg:grid-cols-[minmax(0,36rem)_minmax(0,1fr)] lg:gap-14")}>
      <div className="max-w-xl">
      {!failed && <div className="h-1.5 overflow-hidden rounded-full bg-hover" role="progressbar" aria-label={say("index-progress.indexing")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(job.progress * 100)}><div className="h-full rounded-full bg-thread transition-[width] duration-500" style={{ width: `${Math.max(2, job.progress * 100)}%` }} /></div>}
      <ol className="mt-5 grid" aria-live="polite">
        {stages.map(([id, label], i) => {
          const done = i < at, now = i === at;
          return (
            // The stages hang on one thread: a knot for each, and the thread is gold as far as the work has come.
            <li key={id} aria-current={now ? "step" : undefined} className={cx("relative flex flex-wrap items-center gap-x-3 gap-y-0.5 pb-3 last:pb-0", !done && !now && "text-faint", done && "text-muted", i < stages.length - 1 && "before:absolute before:top-4.5 before:-bottom-0.5 before:left-[0.4375rem] before:w-0.5 before:rounded-full", i < stages.length - 1 && (done ? "before:bg-thread" : "before:bg-line"))}>
              <span className="flex size-4 items-center justify-center">{done ? <span className="flex size-4 items-center justify-center rounded-full bg-thread text-bg"><Check className="size-2.5" strokeWidth={3} /></span> : now && cancelled ? <Minus className="size-3.5 text-muted" /> : now && failed ? <X className="size-3.5 text-danger" /> : now ? <span className="size-3.5 animate-pulse-soft rounded-full border-[3px] border-thread" /> : <span className="size-2.5 rounded-full border-2 border-line-strong/60" />}</span>
              <span className={cx(now && "font-semibold")}>{label}</span>
              {now && !failed && job.message && job.message !== label && <span data-testid="index-message" className="text-xs text-muted tabular-nums max-sm:w-full max-sm:pl-7">{job.message}</span>}
            </li>
          );
        })}
      </ol>
      {lost && !failed && <p role="status" data-testid="index-lost" className="mt-5 text-[0.8125rem] text-muted">{say("index-progress.repoclew-is-not-answering-right-now")}</p>}
      {usable && !failed && <div role="status" className="mt-6 flex flex-wrap items-center gap-3 rounded-lg border border-line-strong/60 bg-raised px-4 py-3 shadow-key"><p className="mr-auto min-w-0 flex-1 basis-64"><span className="font-medium">{say("index-progress.you-can-read-the-files-already")}</span> <span className="text-muted">{say("index-progress.connections-between-them-are-still-being")}</span></p><ButtonLink size="sm" href={repoHref("workspace", repo.id)} data-testid="index-open-files">{say("index-progress.open-the-files")}</ButtonLink></div>}
      {!failed && (stuck ? (
        <div role="status" data-testid="index-stuck" className="mt-6 rounded-lg border border-line-strong/60 bg-raised p-4 shadow-key">
          <p className="font-medium">{say("index-progress.no-worker-has-picked-this-up")}</p>
          <p className="mt-1 text-muted">{say("index-progress.imports-are-read-by-a-separate")}</p>
          <div className="mt-3 flex gap-2">
            <ButtonLink size="sm" href="/app/">{say("index-progress.back-to-projects")}</ButtonLink>
            <Button size="sm" variant="ghost" busy={busy} data-testid="index-cancel" onClick={stop}>{say("index-progress.stop-this-import")}</Button>
          </div>
        </div>
      ) : <Button size="sm" variant="ghost" className="mt-5 -ml-2" busy={busy} data-testid="index-cancel" onClick={stop}>{say("index-progress.stop-this-import")}</Button>)}
      <Confirm open={asking && !failed} onOpenChange={setAsking} title={say("index-progress.stop-this-import-2")} action={say("index-progress.stop-import")} onConfirm={() => act("cancel")}>{say("index-progress.there-is-no-earlier-version-of")}</Confirm>
      {cancelled && (
        <div role="status" data-testid="index-cancelled" className="mt-6 rounded-lg border border-line-strong/60 bg-raised p-4 shadow-key">
          <p className="font-medium">{say("index-progress.import-cancelled")}</p>
          <p className="mt-1 text-muted">{repo.version ? say("index-progress.nothing-changed-the-version-below-is") : say("index-progress.nothing-was-indexed-start-again-when")}</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" busy={busy} data-testid="index-retry" onClick={() => void act("retry")}>{say("index-progress.start-again")}</Button>
            <ButtonLink size="sm" variant="ghost" href="/app/import/">{say("index-progress.import-something-else")}</ButtonLink>
          </div>
        </div>
      )}
      {failed && !cancelled && (
        <div role="alert" className="mt-6 rounded-lg border border-danger/30 bg-danger-wash p-4">
          <p className="font-medium">{say("index-progress.indexing-stopped")}</p>
          <p className="mt-1 text-muted" data-testid="index-error">{job.error || say("index-progress.no-reason-was-recorded")}</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" busy={busy} data-testid="index-retry" onClick={() => void act("retry")}>{say("index-progress.try-again")}</Button>
            <ButtonLink size="sm" variant="ghost" href="/app/import/">{say("index-progress.import-something-else")}</ButtonLink>
          </div>
        </div>
      )}
      </div>
      {side && (
        <aside className="h-fit max-w-md border-line text-[0.875rem] lg:border-l lg:pl-10">
          <h2 className="mb-3 font-display text-[1.0625rem] font-semibold">{say("index-progress.when-it-is-ready")}</h2>
          <ul className="grid gap-3.5">{READY.map(([page, title, text]) => { const Icon = PAGE_ICON[page]; return <li key={page} className="flex gap-3"><Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" /><span><span className="block font-medium">{title}</span><span className="block text-muted">{text}</span></span></li>; })}</ul>
        </aside>
      )}
    </div>
  );
}

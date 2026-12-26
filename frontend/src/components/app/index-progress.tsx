"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Check, Minus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, ButtonLink } from "@/components/ui/basic";
import { Confirm, toastError } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { wasCancelled } from "@/lib/format";
import { useStatus } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import type { Job, Repo } from "@/lib/types";

const STAGES = [["queued", "Waiting for a worker"], ["download", "Downloading from GitHub"], ["read", "Reading files"], ["parse", "Parsing code"], ["link", "Connecting files, functions and requests"], ["store", "Saving the index"], ["search", "Preparing search"]] as const;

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
  return (
    <div data-testid="index-progress" data-status={job.status} data-stage={job.stage} className="max-w-xl">
      {!failed && <div className="h-1.5 overflow-hidden rounded-full bg-hover" role="progressbar" aria-label="Indexing" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(job.progress * 100)}><div className="h-full rounded-full bg-thread transition-[width] duration-500" style={{ width: `${Math.max(2, job.progress * 100)}%` }} /></div>}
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
      {lost && !failed && <p role="status" data-testid="index-lost" className="mt-5 text-[0.8125rem] text-muted">RepoClew is not answering right now, so this may be out of date. The page keeps asking.</p>}
      {usable && !failed && <div role="status" className="mt-6 flex flex-wrap items-center gap-3 rounded-lg border border-line-strong/60 bg-raised px-4 py-3 shadow-key"><p className="mr-auto min-w-0 flex-1 basis-64"><span className="font-medium">You can read the files already.</span> <span className="text-muted">Connections between them are still being worked out.</span></p><ButtonLink size="sm" href={repoHref("workspace", repo.id)} data-testid="index-open-files">Open the files</ButtonLink></div>}
      {!failed && (stuck ? (
        <div role="status" data-testid="index-stuck" className="mt-6 rounded-lg border border-line-strong/60 bg-raised p-4 shadow-key">
          <p className="font-medium">No worker has picked this up yet</p>
          <p className="mt-1 text-muted">Imports are read by a separate process on the server. It may be busy with another import, or it may not be running. This one keeps its place and starts by itself, so you can leave this page.</p>
          <div className="mt-3 flex gap-2">
            <ButtonLink size="sm" href="/app/">Back to projects</ButtonLink>
            <Button size="sm" variant="ghost" busy={busy} data-testid="index-cancel" onClick={stop}>Stop this import</Button>
          </div>
        </div>
      ) : <Button size="sm" variant="ghost" className="mt-5 -ml-2" busy={busy} data-testid="index-cancel" onClick={stop}>Stop this import</Button>)}
      <Confirm open={asking && !failed} onOpenChange={setAsking} title="Stop this import?" action="Stop import" onConfirm={() => act("cancel")}>There is no earlier version of this repository, so there will be nothing to read. You can start the import again later.</Confirm>
      {cancelled && (
        <div role="status" data-testid="index-cancelled" className="mt-6 rounded-lg border border-line-strong/60 bg-raised p-4 shadow-key">
          <p className="font-medium">Import cancelled</p>
          <p className="mt-1 text-muted">{repo.version ? "Nothing changed. The version below is still in use." : "Nothing was indexed. Start again when you want to."}</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" busy={busy} data-testid="index-retry" onClick={() => void act("retry")}>Start again</Button>
            <ButtonLink size="sm" variant="ghost" href="/app/import/">Import something else</ButtonLink>
          </div>
        </div>
      )}
      {failed && !cancelled && (
        <div role="alert" className="mt-6 rounded-lg border border-danger/30 bg-danger-wash p-4">
          <p className="font-medium">Indexing stopped</p>
          <p className="mt-1 text-muted" data-testid="index-error">{job.error || "No reason was recorded."}</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" busy={busy} data-testid="index-retry" onClick={() => void act("retry")}>Try again</Button>
            <ButtonLink size="sm" variant="ghost" href="/app/import/">Import something else</ButtonLink>
          </div>
        </div>
      )}
    </div>
  );
}

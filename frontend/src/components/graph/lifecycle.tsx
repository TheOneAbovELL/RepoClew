"use client";
import { say } from "@/lib/say";
import { ChevronRight } from "lucide-react";
import { ErrorState, SkeletonText, Sure } from "@/components/ui/basic";
import { More, Only, Place } from "@/components/workspace/shared";
import { where } from "@/lib/format";
import { isMissing } from "@/lib/api";
import { useRepoData } from "@/lib/hooks";
import type { Lifecycle as Life } from "@/lib/types";

/** How the program starts: each way in, with its steps in order. The first one is open. */
export function Lifecycle({ repo, wrap, quiet }: { repo: string; wrap?: (x: React.ReactNode) => React.ReactNode; quiet?: boolean }) {
  const q = useRepoData<Life>(repo, "lifecycle"), d = q.data, out = (x: React.ReactNode) => (wrap ? wrap(x) : x);
  if (q.isError) return isMissing(q.error) ? null : out(<ErrorState error={q.error} onRetry={() => void q.refetch()} />);
  if (!d) return out(<SkeletonText lines={5} />);
  if (!d.starts.length) return wrap ? null : <p className="text-muted">{say("lifecycle.no-place-was-recognised-where-this")}</p>;
  return out(
    <div data-testid="lifecycle" className="divide-y divide-line border-y border-line">
      {d.starts.map((s, i) => {
        const cut = s.title.indexOf(": "), path = s.title.slice(0, Math.max(0, cut)), what = cut > 0 ? s.title.slice(cut + 2) : s.title;
        const steps = s.steps.length > 1 && s.steps[0]!.text === what ? s.steps.slice(1) : s.steps;
        return (
          <details key={i} open={i === 0} className="group">
            <summary className="flex list-none items-start gap-3 px-4 py-2.75 -outline-offset-2 transition-colors hover:bg-hover/70"><ChevronRight className="mt-0.5 size-4 shrink-0 text-faint transition-transform group-open:rotate-90" aria-hidden /><span className="min-w-0 flex-1"><span className="font-medium">{what}</span><span className="block truncate font-mono text-xs text-faint">{path}</span></span><span className="shrink-0 text-xs text-faint">{steps.length === 1 ? say("lifecycle.1-step") : say("lifecycle.steps", steps.length)}</span></summary>
            <div className="pt-1 pr-4 pb-4 pl-11">
              <More as="ol" items={steps} first={8}>{(x, k) => {
                const [, said = "", code = ""] = /^([^:(]{3,60}): (.+\(.*)$/.exec(x.text) ?? []; // “What it does: the call”.
                return <li key={k} className="grid grid-cols-[1.5rem_1fr]"><span className="pt-1 text-xs text-faint tabular-nums">{x.ordered === false ? <span aria-label={say("lifecycle.order-not-known")} title={say("lifecycle.the-source-does-not-settle-when")}>·</span> : steps.slice(0, k + 1).filter((s) => s.ordered !== false).length}</span><Place symbol={x.symbol} path={x.path} start={x.line} end={x.line} title={code ? <><span className="block font-normal">{said}</span><code className="text-xs font-normal break-all text-muted">{code}</code></> : <span className="font-normal">{x.text}</span>} note={`${where(x.path, x.line)}`} below={(!!x.when || x.ordered === false) && <>{x.when && <Only when={[{ text: x.when, line: x.line }]} />}{x.ordered === false && <span className="block text-2xs text-faint">{say("lifecycle.its-place-in-the-order-is")}</span>}</>} aside={<Sure certainty={x.certainty} quiet={quiet} />} /></li>;
              }}</More>
            </div>
          </details>
        );
      })}
    </div>,
  );
}

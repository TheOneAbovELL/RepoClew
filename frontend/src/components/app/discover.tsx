"use client";
import { rich, say } from "@/lib/say";
import { ArrowRight, Check } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Inline } from "@/components/ui/code";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { leads, type Lead } from "@/lib/discover";
import { local, useRepoData } from "@/lib/hooks";
import { codeHref } from "@/lib/links";
import type { Catalogue, Languages, Overview, RepoFull } from "@/lib/types";
import { useWork } from "@/lib/workspace";
import { Fact, Section } from "./shell";

const key = (repo: string) => `rc-seen-${repo}`;

/** A way into an unknown repository: a few questions made from what is in it. Each opens the view that answers it. */
export function Discover({ repo, ov }: { repo: string; ov: Overview }) {
  const router = useRouter(), starts = useRepoData<Catalogue>(repo, "catalogue", { limit: 8 });
  const [seen, setSeen] = useState<string[]>(() => (local.get(key(repo)) ?? "").split(",").filter(Boolean));
  const list = leads(repo, ov, starts.data?.flows ?? []);
  if (seen.includes("hidden") || (!starts.isPending && list.length < 2)) return null;
  const mark = (id: string) => { const next = [...new Set([...seen, id])]; local.set(key(repo), next.join(",")); setSeen(next); };
  const go = (l: Lead) => {
    mark(l.id);
    if (l.open) useWork.setState({ right: "explain", explainView: "behaviour" });
    router.push(l.href ?? codeHref(repo, l.open!.path, l.open!.start, l.open!.end));
  };
  return (
    <Section title={say("discover.new-to-this-code-start-with")} testid="discover" aside={<button type="button" data-testid="discover-hide" onClick={() => mark("hidden")} className="rounded-sm hover:text-text">{say("discover.hide")}</button>}>
      <ol className="sheet divide-y divide-line" aria-busy={starts.isPending}>
        {list.map((l, i) => {
          const done = seen.includes(l.id);
          return (
            <li key={l.id}>
              <button type="button" data-testid="discover-question" data-lead={l.id} onClick={() => go(l)} className="group flex w-full items-center gap-3.5 px-4 py-3 text-left -outline-offset-2 transition-colors hover:bg-hover/70">
                <span className={cx("flex size-5.5 shrink-0 items-center justify-center rounded-full border text-2xs font-medium tabular-nums", done ? "border-text bg-text text-bg" : "border-line-strong text-muted")}>{done ? <Check className="size-3" strokeWidth={3} aria-label={say("discover.opened")} /> : i + 1}</span>
                <span className="min-w-0 flex-1 break-words"><Inline text={l.question} /></span><span className="shrink-0 text-xs text-faint max-sm:hidden">{l.answer}</span><ArrowRight className="size-4 shrink-0 text-faint transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-text" aria-hidden />
              </button>
            </li>
          );
        })}
      </ol>
    </Section>
  );
}

const Line = ({ dashed }: { dashed?: boolean }) => <svg width="22" height="6" aria-hidden className="mt-1.5 shrink-0"><line x2="22" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={dashed ? "4 3" : undefined} /></svg>;

/** What the answers rest on, and what no reading of the source can tell. */
export function Trust({ repo }: { repo: RepoFull }) {
  const languages = useQuery({ queryKey: ["languages"], queryFn: () => api.get<Languages>("/languages"), staleTime: Infinity });
  const notes = repo.languages.filter((l) => l.share >= 0.1).slice(0, 2).map((l) => languages.data?.languages.find((x) => x.id === l.id)).filter((l) => !!l?.notes);
  return (
    <Fact title={say("discover.how-far-to-trust-this")} testid="repo-trust">
      <p className="text-[0.8125rem] text-muted">{say("discover.everything-here-is-read-from-the")}</p>
      <ul className="mt-2.5 grid gap-1.5 text-[0.8125rem] text-muted"><li className="flex gap-2"><Line /><span>{rich("discover.found-in-the-source-itself", <span className="text-text">{say("discover.verified")}</span>)}</span></li><li className="flex gap-2"><Line dashed /><span>{rich("discover.a-likely-match-not-proven", <span className="text-text">{say("discover.inferred")}</span>)}</span></li></ul>
      <details className="mt-3 text-[0.8125rem] text-muted"><summary className="w-fit rounded-sm text-text">{say("discover.what-it-cannot-know")}</summary>
        <ul className="mt-1.5 grid gap-1.5 border-l border-line pl-3 text-xs"><li>{say("discover.which-way-the-program-takes-with")}</li><li>{say("discover.code-that-is-chosen-by-name")}</li><li>{say("discover.what-libraries-and-other-systems-do")}</li>{notes.map((l) => <li key={l!.id}><span className="text-text">{l!.name}</span>: {l!.notes}</li>)}</ul></details>
    </Fact>
  );
}

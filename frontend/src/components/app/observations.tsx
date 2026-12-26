import Link from "next/link";
import { Sure } from "@/components/ui/basic";
import { More } from "@/components/workspace/shared";
import { Inline } from "@/components/ui/code";
import { shortNames } from "@/lib/format";
import { codeHref } from "@/lib/links";
import type { Observation } from "@/lib/types";

/** Findings about the structure. Each one links to the lines it rests on. */
export function Observations({ repo, list }: { repo: string; list: Observation[] }) {
  return (
    <More items={list} as="ol" className="grid grid-cols-1 gap-5 [overflow-wrap:anywhere]">
      {(o, i) => (
        <li key={i}>
          <div className="flex items-baseline justify-between gap-3"><p className="min-w-0 font-medium">{o.title}</p><Sure certainty={o.certainty} quiet className="shrink-0" /></div>
          <p className="mt-0.5 text-[0.8125rem] text-muted"><Inline text={o.text} /></p>
          <p className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5">{o.evidence.slice(0, 5).map((e, _i, shown) => <Link key={`${e.path}:${e.line}`} href={codeHref(repo, e.path, e.line)} title={e.path} className="rounded-sm font-mono break-all text-2xs text-muted underline decoration-line-strong/60 underline-offset-3 transition-colors hover:text-text hover:decoration-marker-text">{shortNames(shown.map((x) => x.path), 2).get(e.path)}:{e.line}</Link>)}</p>
        </li>
      )}
    </More>
  );
}

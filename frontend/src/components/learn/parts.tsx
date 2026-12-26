"use client";
import { rich, say } from "@/lib/say";
import { BookOpen, PenLine } from "lucide-react";
import Link from "next/link";
import { LevelPicker, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { cx } from "@/lib/cx";
import { ago, where } from "@/lib/format";
import { usePrefs } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { LearnPlace, LearnStep, Point, Term } from "@/lib/types";
import { openCode } from "@/lib/workspace";

const SOURCE = "inline-flex max-w-full items-baseline rounded-sm font-mono text-[0.6875rem] text-faint underline decoration-line-strong/50 underline-offset-3 hover:text-text";

/** The line that proves a sentence. With a repository it leads there; without one the page is inside a repository already. */
export const Source = ({ path, line = 1, className, repo }: { path?: string; line?: number; className?: string; repo?: string }) => (!path ? null : repo ? <Link href={codeHref(repo, path, line)} title={where(path, line)} className={cx(SOURCE, className)}><span className="truncate">{rich("parts.line", path.split("/").at(-1), line)}</span></Link> : <button type="button" onClick={() => openCode(path, line)} title={where(path, line)} className={cx(SOURCE, className)}><span className="truncate">{rich("parts.line", path.split("/").at(-1), line)}</span></button>);

/** Facts, each with its source. General knowledge is marked, because this repository does not prove it. */
export function Points({ items, className }: { items: Point[]; className?: string }) {
  return (
    <ul className={cx("grid gap-3", className)}>
      {items.map((p, i) => <li key={i} className={p.source === "person" ? "border-l-2 border-accent pl-3" : undefined}><p className={cx("leading-relaxed", p.source === "person" && "whitespace-pre-wrap")}>{p.source === "person" ? p.text : <Inline text={p.text} />}</p>
        {(p.path || p.source === "knowledge" || p.source === "person" || p.certainty === "inferred") && <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5"><Source path={p.path} line={p.line} repo={p.repository} />{p.source === "knowledge" && <span className="inline-flex items-center gap-1 text-2xs text-faint"><BookOpen aria-hidden className="size-3" />{say("parts.general-knowledge")}</span>}{p.source === "person" && <span className="inline-flex flex-wrap items-center gap-1 text-2xs text-faint" data-testid="by-person"><PenLine aria-hidden className="size-3" />{rich("parts.written-by", p.author)}{p.at && `, ${ago(p.at)}`}{p.changed && say("parts.the-code-was-changed-since")}</span>}{p.certainty === "inferred" && <Sure certainty="inferred" />}</p>}</li>)}
    </ul>
  );
}

export const Terms = ({ items }: { items: Term[] }) => <dl className="grid gap-2.5">{items.map((t) => <div key={t.term}><dt className="font-medium">{t.term}</dt><dd className="text-muted"><Inline text={t.text} /></dd></div>)}</dl>;

/** One reader level for every screen. Changing it keeps the place. */
export function Reader({ className }: { className?: string }) {
  const { level, setLevel } = usePrefs();
  return <LevelPicker value={level} onChange={setLevel} testid="reader" className={className} />;
}

/** Where a step or a remembered place leads. */
export function hrefOf(repo: string, x: Pick<LearnStep | LearnPlace, "kind" | "target">): string {
  const t = x.target;
  if (x.kind === "technologies") return repoHref("learn", repo, { view: "technologies", id: t.id });
  if (x.kind === "architecture") return repoHref("architecture", repo, { view: "map", learn: t.chapter ?? "1" });
  if (x.kind === "lesson") return repoHref("learn", repo, { lesson: t.key ?? t.lesson });
  if (x.kind === "tour") return repoHref("architecture", repo, { view: "map", tour: t.id ?? t.tour });
  if (x.kind === "flow") return repoHref("architecture", repo, { view: "flow", symbol: t.symbol_id ?? t.symbol });
  if (x.kind === "change") return repoHref("architecture", repo, { view: "impact", symbol: t.symbol_id ?? t.symbol, path: t.symbol_id || t.symbol ? undefined : t.path });
  return repoHref("learn", repo, { view: "story", symbol: t.symbol_id ?? t.symbol, path: t.path });
}

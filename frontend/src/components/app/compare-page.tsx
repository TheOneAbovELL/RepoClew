"use client";
import { rich, say } from "@/lib/say";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { ButtonLink, Empty, ErrorState, SkeletonText, smallSelectClass, Sure } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { symbolProps } from "@/components/ui/symbol-menu";
import { Address, doubtOf, More } from "@/components/workspace/shared";
import { isMissing } from "@/lib/api";
import { cx } from "@/lib/cx";
import { num, plural, versionName, where } from "@/lib/format";
import { useRepo, useRepoData, useRepoId } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { difference } from "@/lib/ranking";
import { baseName } from "@/lib/tree";
import type { Change, Compare, Version } from "@/lib/types";
import { NoRepo, RepoGone } from "./overview-page";
import { Fact, Page, Section } from "./shell";

export function ComparePage() {
  const id = useRepoId(), repo = useRepo(id), params = useSearchParams(), router = useRouter(), versions = useRepoData<Version[]>(id, "versions");
  const ready = (versions.data ?? []).filter((v) => v.status === "ready").sort((a, b) => b.number - a.number), asked = { from: Number(params.get("from")) || 0, to: Number(params.get("to")) || 0 };
  const to = asked.to || ready.find((v) => v.current)?.number || 0, from = asked.from || ready.find((v) => v.number < to)?.number || 0;
  const q = useRepoData<Compare>(id, "compare", { from, to }, { enabled: from > 0 && to > 0 && from !== to });
  if (!id) return <NoRepo />;
  if (repo.isError) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  const pick = (which: "from" | "to") => (
    <span className="w-44"><select data-testid={`compare-${which}`} aria-label={which === "from" ? say("compare-page.earlier-version") : say("compare-page.later-version")} className={smallSelectClass} value={which === "from" ? from : to} onChange={(e) => router.replace(repoHref("compare", id, { from, to, [which]: Number(e.target.value) }))}>
      {ready.map((v) => <option key={v.id} value={v.number} disabled={which === "from" ? v.number >= to : v.number <= from}>{versionName(v)}{v.current ? say("compare-page.shown-now") : ""}</option>)}
    </select></span>
  );
  const none = versions.data && ready.length < 2, d = q.data;
  return (
    <Page title={say("compare-page.what-changed")} about={<>{rich("compare-page.one-version-against-another-both-are", <Link className="underline underline-offset-3" href={repoHref("repo", id)}>{repo.data?.name}</Link>, <Link className="underline underline-offset-3" href={repoHref("architecture", id, { view: "impact", show: "pasted" })}>{say("compare-page.pasted-and-checked")}</Link>)}</>}
      actions={!none && ready.length > 0 && <div className="flex flex-wrap items-center gap-2 text-[0.8125rem] text-muted">{pick("from")}<span>{say("compare-page.to")}</span>{pick("to")}</div>}>
      {none ? <div data-testid="compare-none"><Empty title={say("compare-page.there-is-only-one-version-so")} action={<ButtonLink href={repoHref("repo", id)}>{say("compare-page.back-to-the-overview")}</ButtonLink>}>{say("compare-page.upload-a-newer-copy-or-get")}</Empty></div>
        : versions.isError ? <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />
          : q.isError ? (isMissing(q.error) ? <Empty title={say("compare-page.these-versions-cannot-be-compared")}>{q.error.message}</Empty> : <ErrorState error={q.error} onRetry={() => void q.refetch()} />)
            : versions.data && !(from > 0 && to > 0 && from !== to) ? <Empty title={say("compare-page.choose-two-different-versions")}>{say("compare-page.there-is-nothing-to-compare-this")}</Empty>
            : !d ? <SkeletonText lines={10} /> : <Result key={`${d.from}-${d.to}`} repo={id} d={d} current={!!ready.find((v) => v.number === d.to)?.current} />}
    </Page>
  );
}

const GROUPS: { id: Change; title: string; about: string }[] = [
  { id: "removed", title: say("compare-page.removed"), about: "" }, { id: "signature", title: say("compare-page.what-they-take-or-give-back"), about: "" }, { id: "moved", title: say("compare-page.moved-or-renamed"), about: "" }, { id: "body", title: say("compare-page.code-inside-changed"), about: say("compare-page.they-are-called-the-same-way") }, { id: "added", title: say("compare-page.added"), about: "" },
];
const FILE: Record<string, string> = { changed: "Changed", renamed: say("compare-page.moved-or-renamed"), added: "Added", removed: "Removed" };
const LEVEL: Record<string, string> = { high: say("compare-page.likely-to-break"), medium: say("compare-page.worth-checking"), low: say("compare-page.good-to-know") };

function Result({ repo, d, current }: { repo: string; d: Compare; current: boolean }) {
  // The workspace shows the version in use. Links only make sense for places in that one.
  const At = ({ path, line, end, children, className }: { path: string; line?: number; end?: number; children: ReactNode; className?: string }) => (current ? <Link href={codeHref(repo, path, line, end)} className={cx("rounded-sm underline decoration-line-strong underline-offset-3 hover:decoration-marker-text", className)}>{children}</Link> : <span className={className}>{children}</span>);
  const c = d.counts ?? {}, nothing = !d.files.length;
  if (nothing) return <div data-testid="compare" data-from={d.from} data-to={d.to}><Empty title={say("compare-page.the-two-versions-are-the-same")}>{say("compare-page.no-file-differs")}</Empty></div>;
  return (
    <div data-testid="compare" data-from={d.from} data-to={d.to}>
      <p className="max-w-3xl text-lg leading-relaxed">{sentence(d)}</p>
      <div className="mt-4 mb-9">{current && <ButtonLink data-testid="compare-on-map" href={repoHref("architecture", repo, { view: "map", mark: `changes:${d.from}-${d.to}` })}>{say("compare-page.show-on-the-map")}</ButtonLink>}</div>
      <div className="grid grid-cols-1 gap-x-10 gap-y-11 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="min-w-0">
          <Section title={say("compare-page.what-to-check")} testid="compare-risks">
            {!d.risks.length ? <p className="text-muted">{say("compare-page.nothing-in-the-structure-points-to")}</p> : (
              <More items={together(d.risks)} first={8} className="sheet divide-y divide-line [&>*]:px-4">{(r, i) => (
                <div key={i} data-testid="compare-risk" data-level={r.level} className="py-2.5"><div className="flex items-baseline justify-between gap-3"><p className={cx("text-xs", r.level === "high" ? "font-semibold" : "text-muted")}>{LEVEL[r.level]}</p>{r.certainty && <Sure certainty={r.certainty} className="shrink-0" />}</div>
                  <p className="mt-0.5 break-words">{r.text}</p><p className="mt-0.5 flex flex-wrap gap-x-4 font-mono text-xs text-muted">{r.at.slice(0, 6).map((x) => <At key={`${x.path}:${x.line}`} path={x.path} line={x.line}>{where(x.path, x.line)}</At>)}{r.at.length > 6 && <span className="font-sans">{rich("compare-page.and-more", num(r.at.length - 6))}</span>}</p></div>
              )}</More>
            )}
          </Section>
          {d.symbols.length > 0 && (
            <Section title={say("compare-page.functions-and-types")} testid="compare-symbols">
              <div className="grid gap-6">{GROUPS.map((g) => {
                const list = d.symbols.filter((s) => s.change === g.id);
                return list.length > 0 && (
                  <section key={g.id}><h3 className="text-[0.8125rem] font-medium">{g.title} <span className="font-normal text-faint">{num(c[g.id] ?? list.length)}</span></h3>{g.about && <p className="text-xs text-muted">{g.about}</p>}
                    <More items={list} first={g.id === "body" || g.id === "added" ? 6 : 10} className="sheet mt-2 divide-y divide-line [&>*]:px-4">{(s, i) => (
                      <div key={i} data-testid="compare-symbol" data-change={s.change} className="py-2"><p className="flex flex-wrap items-baseline gap-x-2">{s.change === "removed" ? <span className="font-medium">{s.symbol.name}</span> : <span {...(current ? symbolProps(s.symbol) : {})}><At path={s.symbol.path} line={s.symbol.start} end={s.symbol.end} className="font-medium">{s.symbol.name}</At></span>}<span className="min-w-0 truncate text-xs text-faint">{rich("compare-page.in", s.symbol.kind, s.symbol.path)}</span></p>
                        {(s.change === "signature" || s.change === "moved") && <Both before={s.before} after={s.after} />}{s.text && <p className="mt-1 text-xs text-muted">{s.text}</p>}{s.change === "added" && s.symbol.summary && <p className="text-[0.8125rem] text-muted"><Inline text={s.symbol.summary} /></p>}</div>
                    )}</More></section>
                );
              })}</div>
            </Section>
          )}
          {d.endpoints.length > 0 && <Section title={say("compare-page.addresses-of-the-web-interface")} testid="compare-endpoints"><More items={d.endpoints} first={10} className="sheet divide-y divide-line [&>*]:px-4">{(e, i) => <div key={i} className="py-2"><p><span className="mr-2 text-xs text-muted">{FILE[e.change]}</span><Address method={e.method} path={e.path} doubt={doubtOf(e)} /></p><p className="text-[0.8125rem] text-muted">{e.text}</p></div>}</More></Section>}
          {d.affected.length > 0 && <Section title={say("compare-page.places-that-use-what-changed")} testid="compare-affected"><More items={d.affected} first={10} className="sheet divide-y divide-line [&>*]:px-4">{(a, i) => <div key={i} className="flex items-start justify-between gap-3 py-2"><div className="min-w-0"><p {...(current ? symbolProps(a.symbol) : {})}><At path={a.path} line={a.line} className="font-medium">{a.symbol.name ?? baseName(a.path)}</At> <span className="text-xs text-faint">{where(a.path, a.line)}</span></p><p className="text-[0.8125rem] text-muted">{a.why}</p></div><Sure certainty={a.certainty} className="mt-1 shrink-0" /></div>}</More></Section>}
        </div>
        <aside className="sheet h-fit min-w-0">
          <Fact title={say("compare-page.files")} testid="compare-files">{Object.keys(FILE).map((k) => {
            const list = d.files.filter((f) => f.change === k);
            return list.length > 0 && <div key={k} className="mb-4"><h3 className="mb-1 text-xs text-muted">{FILE[k]}, {num(list.length)}</h3><More items={list} first={8}>{(f) => <p key={f.path} title={f.path} className="py-0.5 font-mono text-xs break-all">{k === "removed" ? f.path : <At path={f.path}>{f.path}</At>}{f.from_path && <span className="block font-sans text-faint">{rich("compare-page.was", f.from_path)}</span>}</p>}</More></div>;
          })}</Fact>
          {d.dependencies.length > 0 && <Fact title={say("compare-page.dependencies")} testid="compare-dependencies">{(["added", "removed"] as const).map((k) => {
            const list = d.dependencies.filter((x) => x.change === k);
            return list.length > 0 && <div key={k} className="mb-4"><h3 className="mb-1 text-xs text-muted">{FILE[k]}</h3><More items={list} first={8}>{(x, i) => <p key={i} title={x.from ? `${x.from} to ${x.to}` : x.to} className="py-0.5 text-xs">{x.from ? <><span className="font-mono">{baseName(x.from)}</span> <span className="text-muted">{say("compare-page.imports")}</span> <span className="font-mono">{baseName(x.to)}</span></> : <><span className="font-mono">{x.to}</span> <span className="text-muted">{say("compare-page.package")}</span></>}</p>}</More></div>;
          })}</Fact>}
          {d.tests.length > 0 && <Fact title={say("compare-page.tests-worth-running")} testid="compare-tests"><More items={d.tests} first={8}>{(t) => <p key={t.path} className="py-0.5 text-xs"><At path={t.path} className="font-mono break-all">{t.path}</At><span className="block text-muted">{rich("compare-page.uses", t.uses.join(", "))}</span></p>}</More></Fact>}
          <Fact title={say("compare-page.what-this-cannot-show")}><ul className="grid gap-1.5 text-xs text-muted">{(d.limits ?? []).map((t, i) => <li key={i}><Inline text={t} /></li>)}{d.truncated && <li>{say("compare-page.there-is-more-than-can-be")}</li>}{!current && <li>{rich("compare-page.version-is-not-the-one-in", d.to)}</li>}</ul></Fact>
        </aside>
      </div>
    </div>
  );
}

/** The same finding at several places is told once. */
function together(risks: Compare["risks"]) {
  const out = new Map<string, Compare["risks"][number] & { at: { path: string; line: number }[] }>();
  for (const r of risks) {
    const key = `${r.level}|${r.text}`, had = out.get(key), places = r.places?.length ? r.places : [{ path: r.path, line: r.line }];
    if (had) had.at.push(...places); else out.set(key, { ...r, at: [...places] });
  }
  return [...out.values()];
}

function sentence(d: Compare): string {
  const c = d.counts ?? {}, n = (k: Change) => c[k] ?? d.symbols.filter((s) => s.change === k).length;
  const parts = [n("removed") && say("compare-page.removed-2", num(n("removed"))), n("signature") && say("compare-page.called-in-a-new-way", num(n("signature"))), n("moved") && say("compare-page.moved-or-renamed-2", num(n("moved"))), n("body") && say("compare-page.changed-inside", num(n("body"))), n("added") && say("compare-page.added-2", num(n("added")))].filter(Boolean) as string[];
  return say("compare-page.between-version-and-version", plural(c.files ?? d.files.length, "file differs", "files differ"), d.from, d.to, parts.length ? say("compare-page.functions-and-types-2", parts.length > 1 ? say("compare-page.and", parts.slice(0, -1).join(", "), parts.at(-1)) : parts[0]) : say("compare-page.no-function-or-type-changed"));
}

/** Before and after, one under the other, with the part that differs marked. */
export function Both({ before, after }: { before: string; after: string }) {
  const x = difference(before, after);
  return (
    <dl className="mt-1.5 grid grid-cols-[3.25rem_1fr] gap-y-1 text-xs">
      {([["Before", x.before], ["After", x.after]] as const).map(([label, [a, b, z]]) => <div key={label} className="contents"><dt className="text-muted">{label}</dt><dd className="font-mono break-words">{a}{b && <mark className="rounded-xs bg-marker-wash text-text">{b}</mark>}{z}</dd></div>)}
    </dl>
  );
}

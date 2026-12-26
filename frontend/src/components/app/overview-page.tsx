"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FolderOpen, History, MoreHorizontal, Pencil, RefreshCw, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { HistoryCommand } from "@/components/graph/history";
import { ButtonLink, Empty, ErrorState, Field, IconButton, Input, Button, Skeleton, SkeletonText, Switch } from "@/components/ui/basic";
import { CopyButton, Inline } from "@/components/ui/code";
import { FileGlyph, PAGE_ICON } from "@/components/ui/glyph";
import { SystemView } from "./system-view";
import { Confirm, Dialog, Menu, toast, toastError } from "@/components/ui/overlay";
import { api, isMissing, message, upload } from "@/lib/api";
import { cx } from "@/lib/cx";
import { ago, dateTime, num, plural, sourceName, versionName, wasCancelled } from "@/lib/format";
import { busy, useAi, useAiProviders, useConfig, useMe, useRepo, useRepoId, useStatus } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { CompilerIndex, Coverage, Job, Overview, Repo, RepoFull, Version } from "@/lib/types";
import { useRepoData } from "@/lib/hooks";
import { LIMITS, pack, plan } from "@/lib/zip";
import { FlowList } from "@/components/graph/flows";
import { Lifecycle } from "@/components/graph/lifecycle";
import { Discover, Trust } from "./discover";
import { IndexProgress } from "./index-progress";
import { Jump } from "./jump";
import { colours, LanguageBar } from "./language-bar";
import { Fact, Page, Section } from "./shell";
import { Observations } from "./observations";
import { SummaryDrill } from "./summary-drill";

export function NoRepo() {
  return <Page title={say("overview-page.no-repository-chosen")}><Empty icon={PAGE_ICON.repo} title={say("overview-page.pick-a-repository-first")} action={<ButtonLink href="/app/" variant="primary">{say("overview-page.go-to-projects")}</ButtonLink>}>{say("overview-page.this-page-shows-one-repository-at")}</Empty></Page>;
}
export function RepoGone({ error, retry }: { error: unknown; retry: () => void }) {
  return isMissing(error) ? <Page title={say("overview-page.repository-not-found")}><Empty title={say("overview-page.it-is-not-here")} action={<ButtonLink href="/app/" variant="primary">{say("overview-page.go-to-projects")}</ButtonLink>}>{say("overview-page.it-may-have-been-deleted-or")}</Empty></Page>
    : <Page title={say("overview-page.repository")}><ErrorState error={error} onRetry={retry} /></Page>;
}

export function OverviewPage() {
  const id = useRepoId(), repo = useRepo(id);
  if (!id) return <NoRepo />;
  if (repo.isError) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  if (!repo.data) return <Page title={<Skeleton className="h-7 w-48" />}><SkeletonText lines={8} /></Page>;
  return <Loaded key={id} repo={repo.data} />;
}

function Loaded({ repo }: { repo: RepoFull }) {
  const client = useQueryClient();
  const status = useStatus(repo.id, busy(repo.job?.status) || !repo.version);
  const job: Job | null = status.data?.job ?? repo.job, working = busy(job?.status) || job?.status === "failed";
  const ov = repo.overview as Overview, v = repo.version;
  const [seen] = useState(v?.number ?? 0), updated = !!v && seen > 0 && v.number > seen && !working; // A newer version arrived while this page was open.
  const refresh = () => { void client.resetQueries({ queryKey: ["status", repo.id] }); void client.invalidateQueries({ queryKey: ["repo", repo.id] }); void client.invalidateQueries({ queryKey: ["projects"] }); };
  return (
    <Page wide title={<span data-testid="repo-title">{repo.name}</span>} about={<span className="text-[0.8125rem]">{sourceName(repo)}{v && <>{rich("overview-page.indexed", versionName(v), ago(v.indexed_at))}</>}</span>}
      actions={<Manage repo={repo} refresh={refresh} working={busy(job?.status)} />}>
      {job && working && <div className={v ? "mb-10 border-b border-line pb-8" : ""}>{v && <p className="mb-4 font-medium">{wasCancelled(job) ? say("overview-page.the-newer-copy-was-not-indexed") : job.status === "failed" ? say("overview-page.the-newer-copy-could-not-be") : say("overview-page.indexing-a-newer-copy-you-can")}</p>}<IndexProgress job={job} repo={repo} usable={!v && !!status.data?.usable} /></div>}
      {updated && <div role="status" className="mb-9 flex flex-wrap items-center gap-3 rounded-lg border border-line-strong/60 bg-raised px-4 py-3 shadow-key"><p className="mr-auto"><span className="font-medium">{rich("overview-page.is-ready", versionName(v))}</span> <span className="text-muted">{say("overview-page.everything-here-now-shows-it")}</span></p><ButtonLink size="sm" data-testid="compare-latest" href={repoHref("compare", repo.id)}>{say("overview-page.see-what-changed")}</ButtonLink></div>}
      {v && <Facts repo={repo} ov={ov} />}
    </Page>
  );
}

/** One of the main ways on from here. They are numbered in the order that suits somebody who is new. */
function Way({ to, n, title, text, main }: { to: string; n: number; title: string; text: string; main?: boolean }) {
  return (
    <Link href={to} className={cx("group flex items-center gap-4 rounded-xl p-4.5 transition-[background-color,border-color,transform] duration-150 active:translate-y-px", main ? "bg-primary text-on-primary shadow-primary hover:bg-primary-hover" : "border border-line-strong/40 bg-raised shadow-key hover:border-line-strong hover:bg-hover")}>
      <span aria-hidden className={cx("flex size-7 shrink-0 items-center justify-center rounded-full border-2 text-xs font-semibold tabular-nums", main ? "border-marker" : "border-thread")}>{n}</span>
      <span className="min-w-0 flex-1"><span className="block text-[0.9375rem] font-semibold">{title}</span><span className={cx("block text-[0.8125rem]", main ? "opacity-85" : "text-muted")}>{text}</span></span>
      <ArrowRight aria-hidden className="size-4 shrink-0 opacity-60 transition-transform duration-150 group-hover:translate-x-0.5" />
    </Link>
  );
}

function Facts({ repo, ov }: { repo: RepoFull; ov: Overview }) {
  const router = useRouter();
  const c = ov.counts, skipped = repo.version?.stats.skipped;
  const left = skipped ? [skipped.dependencies && `${plural(skipped.dependencies, say("overview-page.dependency-or-build-file"), say("overview-page.dependency-and-build-files"))}`, skipped.binary && plural(skipped.binary, "binary file"), skipped.secrets.length && say("overview-page.that-may-hold-secrets", plural(skipped.secrets.length, "file")), skipped.too_large.length && say("overview-page.the-content-of", plural(skipped.too_large.length, say("overview-page.very-large-file"))), skipped.unsafe && plural(skipped.unsafe, "unsafe entry", "unsafe entries"), skipped.over_limit && say("overview-page.beyond-the-limit", plural(skipped.over_limit, "file"))].filter(Boolean) : [];
  return (
    <>
      <div className="mb-12">
        {ov.about && <p data-testid="repo-about" className="max-w-3xl text-xl leading-relaxed tracking-[-0.008em]">{ov.about} {ov.about_source && <Link href={codeHref(repo.id, ov.about_source, ov.about_line)} className="text-xs whitespace-nowrap text-muted underline underline-offset-3">{rich("overview-page.from", ov.about_source)}</Link>}</p>}
        <p data-testid="repo-structure" className={ov.about ? "mt-3 max-w-3xl text-[0.9375rem] leading-relaxed text-muted" : "max-w-3xl text-xl leading-relaxed"}>{ov.structure}</p>
        {ov.frameworks.length > 0 && <ul aria-label={say("overview-page.built-with")} className="mt-4 flex flex-wrap gap-1.5">{[...ov.frameworks, ...ov.external.map((x) => x.name)].slice(0, 12).map((f) => <li key={f} className="rounded-full border border-line bg-bg px-2.5 py-1 text-xs font-medium shadow-key">{f}</li>)}</ul>}
        <nav aria-label={say("overview-page.where-to-go-from-here")} className="mt-7 grid grid-cols-1 gap-3 md:grid-cols-3">
          <Way to={repoHref("learn", repo.id)} n={1} title={say("overview-page.understand-it-from-zero")} text={say("overview-page.no-knowledge-needed-you-choose-how")} main />
          <Way to={repoHref("architecture", repo.id, { view: "map", learn: 1 })} n={2} title={say("overview-page.learn-how-it-is-built")} text={say("overview-page.a-lesson-beside-the-map-part")} />
          <Way to={repoHref("workspace", repo.id)} n={3} title={say("overview-page.read-the-code")} text={say("overview-page.with-what-it-does-and-why")} />
        </nav>
      </div>
      <Jump />
      <SystemView repo={repo.id} ov={ov} />
      <div className="grid grid-cols-1 gap-x-10 gap-y-11 lg:grid-cols-[minmax(0,1fr)_19rem]">
        {/* One column, or two on a large screen. The order of reading is the same in both. */}
        <div className="min-w-0 min-[1600px]:grid min-[1600px]:grid-cols-2 min-[1600px]:items-start min-[1600px]:gap-x-10">
          <div className="min-w-0 [&>section:last-child]:mb-11 min-[1600px]:[&>section:last-child]:mb-0">
          <Discover repo={repo.id} ov={ov} />
          <Section title={say("overview-page.what-this-program-does")} testid="repo-flows" aside={<Link className="underline underline-offset-3" href={repoHref("architecture", repo.id, { view: "flow" })}>{say("overview-page.full-view")}</Link>}><FlowList repo={repo.id} first={6} onPick={(f) => router.push(f.symbol.id ? repoHref("architecture", repo.id, { view: "flow", symbol: f.symbol.id }) : codeHref(repo.id, f.path, f.line))} /></Section>
          <Lifecycle repo={repo.id} wrap={(x) => <Section title={say("overview-page.how-it-starts")} testid="repo-lifecycle" aside={<Link className="underline underline-offset-3" href={repoHref("architecture", repo.id, { view: "flow", show: "start" })}>{say("overview-page.full-view")}</Link>}>{x}</Section>} />
          </div>
          <div className="min-w-0">
          <SummaryDrill repo={repo.id} short layers={new Map(ov.modules.map((m) => [m.path, m.layer]))} wrap={(x) => <Section title={say("overview-page.how-it-is-divided")} testid="repo-modules" aside={say("overview-page.choose-a-part-to-go-deeper")}>{x}</Section>} />
          {!!ov.observations?.length && <Section title={say("overview-page.worth-knowing")} testid="repo-observations"><Observations repo={repo.id} list={ov.observations} /></Section>}
          <Section title={say("overview-page.most-connected-files")} testid="repo-key-files" aside={say("overview-page.by-how-much-other-code-relies")}>
            <ul className="sheet divide-y divide-line">{ov.key_files.slice(0, 8).map((f) => <FileRow key={f.path} href={codeHref(repo.id, f.path)} path={f.path} text={f.summary || say("overview-page.no-description-in-the-source")} />)}</ul>
          </Section>
          </div>
        </div>
        <aside className="sheet h-fit min-w-0">
          <Fact title={say("overview-page.in-numbers")}>
            <dl className="grid grid-cols-[1fr_auto] gap-y-1.5 text-[0.8125rem] tabular-nums">
              {([["Files", c.files], ["Lines", c.lines], ["Functions", c.functions], ["Types", c.types], [say("overview-page.api-endpoints"), c.endpoints], ["Relationships", c.relationships], [say("overview-page.test-files"), c.tests], [say("overview-page.files-with-syntax-problems"), c.parse_errors]] as [string, number][]).filter(([, n]) => n > 0).map(([k, n]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-right font-medium">{num(n)}</dd></div>)}
            </dl>
          </Fact>
          <Fact title={say("overview-page.languages")} testid="repo-languages">
            <LanguageBar languages={ov.languages} className="h-2" />
            <ul className="mt-3.5 grid gap-1.5 text-[0.8125rem]">{ov.languages.slice(0, 8).map((l, i, all) => <li key={l.id} className="flex items-center gap-2.5"><span className="size-2 rounded-full" style={{ background: colours(all)[i] }} aria-hidden />{l.name}<span className="ml-auto text-muted tabular-nums">{l.share < 0.01 ? "<1" : Math.round(l.share * 100)}%</span></li>)}</ul>
          </Fact>
          {(ov.frameworks.length > 0 || ov.external.length > 0) && (
            <Fact title={say("overview-page.built-with")}>
              {ov.frameworks.length > 0 && <p className="text-[0.8125rem]">{ov.frameworks.join(", ")}</p>}
              {ov.external.map((x) => <p key={x.name} className="mt-2 text-[0.8125rem] text-muted">{rich("overview-page.used-in", <span className="text-text">{x.name}</span>, x.category, <Link className="underline underline-offset-3" href={codeHref(repo.id, x.files[0]!)}>{x.files.length === 1 ? x.files[0]!.split("/").at(-1) : plural(x.files.length, "file")}</Link>)}</p>)}
            </Fact>
          )}
          <Trust repo={repo} />
          <AiSection repo={repo} />
          <Versions repo={repo} />
          {!!ov.coverage?.groups.length && <Fact title={say("overview-page.not-analysed-and-why")} testid="repo-coverage"><Covered repo={repo.id} c={ov.coverage} /></Fact>}
          {ov.compiler_index && <Fact title={say("overview-page.compiler-index")} testid="repo-compiler-index"><Compiled repo={repo.id} x={ov.compiler_index} /></Fact>}
          {left.length > 0 && <Fact title={say("overview-page.never-imported")}><p className="text-[0.8125rem] text-muted">{left.join(", ")}.</p>{!!skipped?.secrets.length && <p className="mt-2 text-xs break-all text-faint">{rich("overview-page.not-stored", skipped.secrets.slice(0, 5).join(", "))}</p>}</Fact>}
        </aside>
      </div>
    </>
  );
}

const FileRow = ({ href, path, text }: { href: string; path: string; text: string }) => (
  <li><Link href={href} className="flex items-start gap-3.5 px-4 py-2.75 -outline-offset-2 transition-colors hover:bg-hover/70"><FileGlyph path={path} className="mt-0.5" /><span className="min-w-0"><span className="block font-mono text-[0.8125rem] break-all">{path}</span><span className="block text-[0.8125rem] text-muted"><Inline text={text} /></span></span></Link></li>
);

function Compiled({ repo, x }: { repo: string; x: CompilerIndex }) {
  const said = Object.values(x.comparison).reduce((a, c) => ({ agreed: a.agreed + c.agreed, corrected: a.corrected + c.corrected, removed: a.removed + c.removed, added: a.added + c.added }), { agreed: 0, corrected: 0, removed: 0, added: 0 });
  return (
    <div className="grid gap-2 text-[0.8125rem] text-muted">
      {x.indexes.map((i, k) => <p key={k}><span className="text-text">{i.tool || say("overview-page.index")} {i.version}</span>{i.root && ` in ${i.root}`}. {i.problem ? <span data-testid="index-problem" className="text-text">{rich("overview-page.not-used", i.problem)}</span> : say("overview-page.used", plural(i.used, "file"))}</p>)}
      {x.of > 0 && <p>{rich("overview-page.it-covers-of-in-the-same", num(x.files), plural(x.of, "file"), said.agreed + said.corrected + said.removed + said.added > 0 && say("overview-page.it-agreed-with-our-own-links", num(said.agreed), num(said.corrected), num(said.removed), num(said.added)))}</p>}
      {x.notice && <p>{x.notice}</p>}
      {x.examples.length > 0 && <details><summary className="w-fit rounded-sm hover:text-text">{say("overview-page.examples-of-what-it-changed")}</summary><ul className="mt-1.5 grid gap-1.5 border-l border-line pl-3 text-xs">{x.examples.slice(0, 6).map((e, i) => <li key={i}>{rich("overview-page.we-had", <Link href={codeHref(repo, e.path, e.line)} className="font-medium text-text underline decoration-line-strong underline-offset-3">{e.name}</Link>, e.what === "removed" ? say("overview-page.leads-nowhere-here") : <>{rich("overview-page.leads-to", <span className="font-mono">{e.index}</span>)}</>, <span className="font-mono">{e.ours}</span>)}</li>)}</ul></details>}
    </div>
  );
}

const LEFT: Record<string, string> = { generated: "Generated", vendored: say("overview-page.copied-from-other-projects"), minified: "Minified", lock: say("overview-page.lock-files"), data: say("overview-page.data-files"), failed: say("overview-page.could-not-be-read"), too_large: say("overview-page.too-large"), over_limit: say("overview-page.beyond-the-limit-2"), unknown: say("overview-page.unknown-file-types") };
function Covered({ repo, c }: { repo: string; c: Coverage }) {
  return (
    <>
      <p className="text-[0.8125rem] text-muted">{rich("overview-page.of-analysed-in-full-the-others", num(c.analysed), plural(c.files, "file"), c.files === 1 ? say("overview-page.was") : say("overview-page.were"))}</p>
      <ul className="mt-2 grid gap-0.5">{c.groups.map((g) => (
        <li key={g.kind} data-testid="coverage-group" data-kind={g.kind}><details className="text-[0.8125rem]"><summary className="rounded-sm py-0.5 hover:bg-panel">{LEFT[g.kind] ?? g.kind}<span className="float-right text-muted tabular-nums">{num(g.files)}</span></summary>
          <div className="mb-2 border-l border-line pl-3"><p className="text-xs text-muted">{g.reason}{g.lines > 0 && say("overview-page.in-total", plural(g.lines, "line"))}</p>
            <ul className="mt-1">{g.examples.slice(0, 6).map((e) => <li key={e.path}><Link href={codeHref(repo, e.path)} title={e.reason} className="block truncate rounded-sm font-mono text-xs text-muted hover:text-text">{e.path}</Link></li>)}{g.files > Math.min(6, g.examples.length) && <li className="text-xs text-faint">{rich("overview-page.and-more", num(g.files - Math.min(6, g.examples.length)))}</li>}</ul></div></details></li>
      ))}</ul>
    </>
  );
}

function AiSection({ repo }: { repo: RepoFull }) {
  const ai = useAi(), providers = useAiProviders(), client = useQueryClient(), [asking, setAsking] = useState(false), [saving, setSaving] = useState(false);
  const save = async (on: boolean) => {
    setSaving(true);
    try {
      await api.patch(`/repositories/${repo.id}`, { ai_enabled: on });
      await client.invalidateQueries({ queryKey: ["repo", repo.id] });
      toast(on ? say("overview-page.ai-is-on-for-this-repository") : say("overview-page.ai-is-off-nothing-more-is"), "success");
    } catch (e) { toastError(e); } finally { setSaving(false); setAsking(false); }
  };
  if (!ai.ready) return providers.isError ? <Fact title={say("overview-page.ai-explanations")}><ErrorState error={providers.error} onRetry={() => void providers.refetch()} /></Fact> : null;
  return (
    <Fact title={say("overview-page.ai-explanations")}>
      {!ai.configured ? <p className="text-[0.8125rem] text-muted">{rich("overview-page.explanations-come-from-static-analysis-and", <Link className="text-text underline underline-offset-3" href="/app/settings/#ai">{say("overview-page.add-a-provider")}</Link>)}</p> : (
        <>
          <div className="flex items-center justify-between gap-3"><span className="text-[0.8125rem]">{repo.ai_enabled ? say("overview-page.on-using", ai.label) : say("overview-page.off-for-this-repository")}</span><Switch label={say("overview-page.send-code-from-this-repository-to")} testid="ai-switch" checked={repo.ai_enabled} disabled={saving} onChange={(on) => (on ? setAsking(true) : void save(false))} /></div>
          <p className="mt-2 text-xs text-muted">{repo.ai_enabled ? say("overview-page.selected-code-related-passages-and-a", ai.all) : say("overview-page.static-analysis-answers-everything-no-code")}</p>
          <Dialog open={asking} onOpenChange={setAsking} title={say("overview-page.send-code-to", ai.label)} description={say("overview-page.this-applies-to-this-repository-only")}>
            <div className="grid gap-3 text-[0.8125rem]">
              <div><p className="font-medium">{say("overview-page.what-is-sent")}</p><p className="text-muted">{say("overview-page.the-lines-you-select-passages-related")}</p></div>
              <div><p className="font-medium">{say("overview-page.when")}</p><p className="text-muted">{say("overview-page.when-you-select-code-ask-the")}</p></div>
              <div><p className="font-medium">{say("overview-page.where")}</p><p className="text-muted">{rich("overview-page.its-own-terms-decide-how-long", ai.all)}</p></div>
              <div><p className="font-medium">{say("overview-page.before-you-agree")}</p><p className="text-muted">{say("overview-page.check-that-you-may-share-this")}</p></div>
              <div className="mt-2 flex justify-end gap-2"><Button onClick={() => setAsking(false)}>{say("overview-page.keep-it-off")}</Button><Button variant="primary" busy={saving} onClick={() => void save(true)} data-testid="ai-accept">{say("overview-page.allow-for-this-repository")}</Button></div>
            </div>
          </Dialog>
        </>
      )}
    </Fact>
  );
}

function Versions({ repo }: { repo: RepoFull }) {
  const q = useRepoData<Version[]>(repo.id, "versions");
  if (!q.data) return q.isError ? <Fact title={say("overview-page.versions")}><ErrorState error={q.error} onRetry={() => void q.refetch()} /></Fact> : null;
  const now = q.data.find((v) => v.current);
  return (
    <Fact title={say("overview-page.versions")} testid="repo-versions">
      <ul className="grid gap-2 text-[0.8125rem]">
        {q.data.slice(0, 5).map((v) => <li key={v.id}>{now && v.status === "ready" && !v.current && <Link data-testid="version-compare" data-version={v.number} href={repoHref("compare", repo.id, { from: Math.min(v.number, now.number), to: Math.max(v.number, now.number) })} className="float-right rounded-sm text-xs text-muted underline underline-offset-3 hover:text-text">{say("overview-page.what-changed-since")}</Link>}<span className={v.current ? "font-medium" : "text-muted"}>{versionName(v)}</span>{v.current ? <span className="text-muted">{say("overview-page.shown-now")}</span> : v.status !== "ready" && <span className="text-muted">, {v.status}</span>}<span className="block text-xs text-faint">{dateTime(v.indexed_at ?? v.created_at)}{v.stats.files ? `, ${plural(v.stats.files, "file")}` : ""}{v.stats.reused ? say("overview-page.unchanged", num(v.stats.reused)) : ""}</span></li>)}
      </ul>
    </Fact>
  );
}

function Manage({ repo, refresh, working }: { repo: Repo; refresh: () => void; working: boolean }) {
  const router = useRouter(), client = useQueryClient(), input = useRef<HTMLInputElement>(null);
  const [renaming, setRenaming] = useState(false), [removing, setRemoving] = useState(false), [busyNow, setBusy] = useState(false), [saving, setSaving] = useState(false), [error, setError] = useState("");
  const gone = useRef(false), id = repo.id;
  useEffect(() => () => { if (gone.current) client.removeQueries({ queryKey: ["repo", id] }); }, [client, id]);
  const [indexing, setIndexing] = useState(false), [index, setIndex] = useState<File | null>(null), [indexRoot, setIndexRoot] = useState(""), [remembering, setRemembering] = useState(false), [watching, setWatching] = useState(false), me = useMe().data, [past, setPast] = useState<File | null>(null);
  const sync = async () => { setBusy(true); try { await api.post(`/repositories/${repo.id}/sync`); refresh(); } catch (e) { toastError(e); } finally { setBusy(false); } };
  const limits = useConfig().data?.limits ?? LIMITS, local = repo.source === "local";
  const watch = `uv run python -m repoclew watch "C:\\path\\to\\project" --account ${me?.email ?? "you@example.com"} --repository "${repo.name.replace(/["`$\\]/g, "")}"`;
  const send = async (picked: File[]) => {
    if (!picked.length) return;
    setBusy(true);
    try {
      const form = new FormData();
      if (local) {
        const chosen = plan(picked.map((file) => ({ path: file.webkitRelativePath || file.name, file })), limits);
        if (!chosen.send.length) throw new Error(say("overview-page.nothing-in-that-folder-can-be"));
        form.set("file", await pack(chosen, () => {}), `${chosen.name}.zip`);
      } else form.set("file", picked[0]!);
      if (index) { form.set("scip", index, index.name); form.set("scip_root", indexRoot.trim()); }
      if (past) form.set("history", past, past.name);
      await upload(`/repositories/${repo.id}/update`, form, () => {}); refresh(); setIndex(null); setIndexRoot(""); setPast(null);
    } catch (e) { toastError(e); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };
  return (
    <>
      <input ref={input} type="file" {...(local ? { webkitdirectory: "", multiple: true } : { accept: ".zip" })} hidden data-testid="repo-update-input" onChange={(e) => void send([...(e.target.files ?? [])])} />
      {repo.source === "github" ? <Button busy={busyNow} disabled={working} onClick={() => void sync()} data-testid="repo-sync"><RefreshCw className="size-3.5" />{say("overview-page.get-the-latest")}</Button> : repo.source === "sample" ? null : <Button busy={busyNow} disabled={working} onClick={() => { setIndex(null); setIndexRoot(""); setPast(null); input.current?.click(); }} data-testid="repo-update">{local ? <FolderOpen className="size-3.5" /> : <Upload className="size-3.5" />}{local ? say("overview-page.read-the-folder-again") : say("overview-page.upload-a-newer-zip")}</Button>}
      <Menu trigger={<IconButton label={say("overview-page.more")} className="size-8" data-testid="repo-menu"><MoreHorizontal className="size-4" /></IconButton>} items={[
        { label: say("overview-page.rename"), icon: <Pencil />, testid: "repo-rename", onSelect: () => setRenaming(true) },
        ...(repo.source === "zip" || local ? [{ label: say("overview-page.update-by-itself"), icon: <RefreshCw />, testid: "repo-watch", onSelect: () => setWatching(true) }, { label: say("overview-page.update-with-the-git-history"), icon: <History />, testid: "repo-update-history", onSelect: () => setRemembering(true) }, { label: say("overview-page.update-with-a-compiler-index"), icon: <Upload />, testid: "repo-update-index", onSelect: () => setIndexing(true) }] : []), "line", { label: say("overview-page.delete-repository"), icon: <Trash2 />, danger: true, testid: "repo-delete", onSelect: () => setRemoving(true) },
      ]} />
      <Dialog open={watching} onOpenChange={setWatching} title={say("overview-page.update-by-itself")}>
        <div className="grid gap-4 text-[0.8125rem]" data-testid="watch-help">
          <p className="text-muted">{rich("overview-page.this-command-watches-the-folder-of", <code className="font-mono text-xs">backend</code>)}</p>
          <div className="flex items-start gap-2 rounded-lg border border-line bg-panel p-3"><code className="min-w-0 flex-1 text-xs leading-relaxed break-all">{watch}</code><CopyButton text={watch} label={say("overview-page.copy-the-command")} /></div>
          <p className="text-muted">{say("overview-page.it-also-brings-the-git-history")}</p>
        </div>
      </Dialog>
      <Dialog open={remembering} onOpenChange={(open) => { setRemembering(open); if (!open) setPast(null); }} title={say("overview-page.update-with-the-git-history")}>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (past) { setRemembering(false); input.current?.click(); } }}>
          <p className="text-[0.8125rem] text-muted">{say("overview-page.run-this-in-the-folder-of")}</p>
          <HistoryCommand />
          <Field label={say("overview-page.history-file")} htmlFor="u-history" hint={say("overview-page.the-history-txt-that-the-command")}><input id="u-history" type="file" accept=".txt" data-testid="update-history-input" onChange={(e) => setPast(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
          <div className="flex justify-end gap-2"><Button onClick={() => { setRemembering(false); setPast(null); }}>{say("overview-page.cancel")}</Button><Button type="submit" variant="primary" disabled={!past} data-testid="update-history-next">{local ? say("overview-page.choose-the-folder") : say("overview-page.choose-the-archive")}</Button></div>
        </form>
      </Dialog>
      <Dialog open={indexing} onOpenChange={(open) => { setIndexing(open); if (!open) { setIndex(null); setIndexRoot(""); } }} title={say("overview-page.update-with-a-compiler-index")}>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (index) { setIndexing(false); input.current?.click(); } }}>
          <p className="text-[0.8125rem] text-muted">{say("overview-page.an-index-belongs-to-one-version")}</p>
          <Field label={say("overview-page.index-file")} htmlFor="u-scip" hint={say("overview-page.usually-called-index-scip")}><input id="u-scip" type="file" accept=".scip" data-testid="update-scip-input" onChange={(e) => setIndex(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
          <Field label={say("overview-page.folder-it-was-made-in")} htmlFor="u-scip-root" hint={say("overview-page.inside-the-project-such-as-web")}><Input id="u-scip-root" value={indexRoot} onChange={(e) => setIndexRoot(e.target.value)} spellCheck={false} autoCapitalize={say("overview-page.none")} /></Field>
          <div className="flex justify-end gap-2"><Button onClick={() => { setIndexing(false); setIndex(null); }}>{say("overview-page.cancel")}</Button><Button type="submit" variant="primary" disabled={!index} data-testid="update-scip-next">{local ? say("overview-page.choose-the-folder") : say("overview-page.choose-the-archive")}</Button></div>
        </form>
      </Dialog>
      <Dialog open={renaming} onOpenChange={setRenaming} title={say("overview-page.rename-repository")}>
        <form className="grid gap-4" onSubmit={async (e) => {
          e.preventDefault();
          const name = String(new FormData(e.currentTarget).get("name"));
          setSaving(true);
          setError("");
          try { await api.patch(`/repositories/${repo.id}`, { name }); refresh(); setRenaming(false); } catch (err) { setError(message(err)); } finally { setSaving(false); }
        }}>
          <Field label={say("overview-page.name")} htmlFor="r-name" error={error} hint={say("overview-page.only-the-name-shown-here-changes")}><Input id="r-name" name="name" defaultValue={repo.name} maxLength={120} /></Field>
          <div className="flex justify-end gap-2"><Button onClick={() => setRenaming(false)}>{say("overview-page.cancel")}</Button><Button type="submit" variant="primary" busy={saving}>{say("overview-page.save")}</Button></div>
        </form>
      </Dialog>
      <Confirm open={removing} onOpenChange={setRemoving} title={say("overview-page.delete", repo.name)} action={say("overview-page.delete-repository")} type={repo.name} onConfirm={async () => {
        await client.cancelQueries({ queryKey: ["repo", repo.id] });
        await api.del(`/repositories/${repo.id}`);
        gone.current = true; // what is kept is dropped when this page is left; dropping it now would ask for the repository again
        router.replace("/app/");
        void client.invalidateQueries({ queryKey: ["projects"] });
        toast(say("overview-page.repository-deleted"), "success");
      }}>{say("overview-page.this-removes-the-stored-source-and")}</Confirm>
    </>
  );
}

"use client";
import { rich, say } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { Button, buttonClass, ButtonLink, Empty, ErrorState, SkeletonText } from "@/components/ui/basic";
import { CopyButton } from "@/components/ui/code";
import { Markdown } from "@/components/ui/markdown";
import { toastError } from "@/components/ui/overlay";
import { api, isMissing, url } from "@/lib/api";
import { cx } from "@/lib/cx";
import { dateTime, versionName } from "@/lib/format";
import { useAi, useRepo, useRepoData, useRepoId } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { Doc, DocHead } from "@/lib/types";
import { NoRepo, RepoGone } from "./overview-page";

export function DocsPage() {
  const id = useRepoId(), repo = useRepo(id), params = useSearchParams(), list = useRepoData<DocHead[]>(id, "documents"), chosen = params.get("doc"), kind = chosen ?? "overview";
  if (!id) return <NoRepo />;
  if (repo.isError) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  const head = list.data?.find((d) => d.kind === kind);
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 gap-10 px-4 pt-10 pb-24 sm:px-6 xl:max-w-[94rem]">
      <nav aria-label={say("docs-page.documents")} className={cx("w-full shrink-0 md:block md:w-64 lg:sticky lg:top-16 lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:overflow-y-auto", chosen && "hidden")}>
        <h1 className="text-[1.375rem] font-bold tracking-[-0.015em]">{say("docs-page.documents")}</h1>
        <p className="mt-1 text-[0.8125rem] text-muted">{rich("docs-page.written-from-the-index-of", repo.data?.version ? versionName(repo.data.version).toLowerCase() : say("docs-page.this-repository"))}</p>
        {list.isError ? <ErrorState className="mt-4" error={list.error} onRetry={() => void list.refetch()} /> : !list.data ? <div className="mt-5"><SkeletonText lines={8} /></div> : (
          <ul className="mt-5 grid gap-0.5">{list.data.map((d) => <li key={d.kind}><Link data-testid="doc-link" data-kind={d.kind} aria-current={d.kind === kind ? "page" : undefined} href={repoHref("docs", id, { doc: d.kind })} className={cx("block rounded-md px-2.5 py-2 transition-colors", d.kind === kind ? "md:bracketed" : "hover:bg-hover")}><span className="flex items-baseline justify-between gap-2"><span className="text-[0.8125rem] font-medium">{d.title}</span>{d.created_at && <span className="text-2xs text-faint">written</span>}</span><span className="block text-xs text-muted">{d.about}</span></Link></li>)}</ul>
        )}
      </nav>
      <div className={cx("sheet h-fit min-w-0 flex-1 p-6 sm:p-10 [&>*]:max-w-3xl", !chosen && "max-md:hidden")}>{head ? <DocView key={kind} repo={id} head={head} /> : list.isError ? <ErrorState className="md:hidden" error={list.error} onRetry={() => void list.refetch()} /> : !list.data ? <SkeletonText lines={10} /> : <Empty title={say("docs-page.there-is-no-such-document")} action={<ButtonLink href={repoHref("docs", id)}>{say("docs-page.all-documents")}</ButtonLink>}>{say("docs-page.the-address-names-a-document-that")}</Empty>}</div>
      {head?.created_at && <OnThisPage key={kind} repo={id} kind={kind} />}
    </div>
  );
}

function DocView({ repo, head }: { repo: string; head: DocHead }) {
  const router = useRouter(), client = useQueryClient(), ai = useAi(), info = useRepo(repo), [busy, setBusy] = useState(false), [notice, setNotice] = useState("");
  const q = useRepoData<Doc>(repo, `documents/${head.kind}`, undefined, { enabled: !!head.created_at }), d = q.data;
  const open = useCallback((path: string, start?: number, end?: number) => router.push(codeHref(repo, path, start, end)), [router, repo]);
  const usesAi = info.data?.ai_enabled && ai.configured && (head.kind === "overview" || head.kind === "onboarding");
  const write = async () => {
    setBusy(true);
    try {
      const made = await api.post<Doc>(`/repositories/${repo}/documents`, { kind: head.kind });
      setNotice(made.notice ?? "");
      client.setQueryData(["repo", repo, `documents/${head.kind}`, {}], made);
      await client.invalidateQueries({ queryKey: ["repo", repo, "documents"], exact: false });
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  const body = useMemo(() => d?.content ?? "", [d]);
  const back = <Link href={repoHref("docs", repo)} className="mb-4 inline-block rounded-sm text-[0.8125rem] text-muted hover:text-text md:hidden">{say("docs-page.all-documents")}</Link>;
  if (q.isError && !isMissing(q.error)) return <>{back}<ErrorState error={q.error} onRetry={() => void q.refetch()} /></>;
  if (!head.created_at || q.isError) return (
    <>{back}<h2 className="font-display text-[1.75rem] leading-tight font-bold tracking-[-0.02em]">{head.title}</h2><p className="mt-1 max-w-prose text-muted">{rich("docs-page.it-has-not-been-written-for", head.about)}</p>
      <Button variant="primary" className="mt-5" busy={busy} onClick={() => void write()} data-testid="doc-generate">{say("docs-page.write-this-document")}</Button>
      {head.kind === "overview" && <p className="mt-6 max-w-prose border-l-2 border-marker pl-3.5 text-[0.8125rem] text-muted">{say("docs-page.new-to-this-repository")} <Link href={repoHref("docs", repo, { doc: "onboarding" })} className="text-text underline underline-offset-3">{say("docs-page.open-the-onboarding-guide")}</Link></p>}
      <p className="mt-3 max-w-prose text-xs text-muted">{usesAi ? say("docs-page.writes-the-introduction-from-selected-passages", ai.label) : say("docs-page.it-is-put-together-from-the")}</p></>
  );
  if (!d) return <SkeletonText lines={10} />;
  return (
    <>{back}
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
        <p className="text-xs text-muted" data-testid="doc-version">{rich("docs-page.describes-version-written-by", d.version, dateTime(d.created_at), d.engine)}</p>
        <div className="flex items-center gap-1.5"><CopyButton text={d.content} label={say("docs-page.copy-as-markdown")} /><Button size="sm" busy={busy} onClick={() => void write()} data-testid="doc-generate">{say("docs-page.write-again")}</Button><a className={buttonClass("secondary", "sm")} download={`${head.kind}.md`} href={url(`/repositories/${repo}/documents/${head.kind}`, { download: true })} data-testid="doc-download"><Download className="size-3.5" />{say("docs-page.download")}</a></div>
      </div>
      {notice && <p className="mb-4 text-[0.8125rem] text-muted">{notice}</p>}
      <div data-testid="doc-content"><Markdown text={body} onOpen={open} /></div>
    </>
  );
}

/** The headings of a written document, to jump between. They are read from the document itself. */
function OnThisPage({ repo, kind }: { repo: string; kind: string }) {
  const q = useRepoData<Doc>(repo, `documents/${kind}`), text = q.data?.content ?? "";
  // A line that begins with two or three number signs, outside a block of code.
  const heads = text.replace(/^```[\s\S]*?^```/gm, "").split("\n").flatMap((l) => { const m = /^(##|###) +(.+)$/.exec(l); return m ? [{ deep: m[1] === "###", title: m[2]!.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[`*_]/g, "") }] : []; });
  if (heads.length < 3) return null;
  const go = (i: number) => document.querySelectorAll('[data-testid="doc-content"] :is(h2, h3)')[i]?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  return (
    <nav aria-label={say("docs-page.on-this-page")} className="sticky top-16 hidden max-h-[calc(100dvh-5rem)] w-56 shrink-0 self-start overflow-y-auto border-l border-line pl-4 text-[0.8125rem] 2xl:block">
      <h2 className="mb-2 text-xs text-faint">{say("docs-page.on-this-page")}</h2>
      <ul className="grid gap-1">{heads.slice(0, 40).map((h, i) => <li key={i}><button type="button" onClick={() => go(i)} className={cx("block w-full truncate rounded-sm text-left text-muted hover:text-text", h.deep && "pl-3")} title={h.title}>{h.title}</button></li>)}</ul>
    </nav>
  );
}

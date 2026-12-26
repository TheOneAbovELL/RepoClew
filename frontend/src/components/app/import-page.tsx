"use client";
import { rich, say } from "@/lib/say";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenText, FileArchive, FolderOpen, GitBranch } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { HistoryCommand } from "@/components/graph/history";
import { Button, ErrorState, Field, Input, selectClass } from "@/components/ui/basic";
import { api, message, upload } from "@/lib/api";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { bytes, num, plural } from "@/lib/format";
import { useAi, useConfig, useProjects } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import type { GithubStatus, Project, Repo } from "@/lib/types";
import { LIMITS, pack, plan, readDirectory, REASONS, type Picked, type Plan, type Reason } from "@/lib/zip";
import { Page } from "./shell";

type Source = "zip" | "github" | "folder" | "sample";
const SOURCES: { id: Source; label: string; text: string; icon: ReactNode }[] = [
  { id: "folder", label: say("import-page.folder"), text: say("import-page.on-this-computer"), icon: <FolderOpen /> }, { id: "zip", label: say("import-page.zip-file"), text: say("import-page.packed-already"), icon: <FileArchive /> }, { id: "github", label: say("import-page.github"), text: say("import-page.public-or-private"), icon: <GitBranch /> }, { id: "sample", label: say("import-page.sample"), text: say("import-page.to-look-around"), icon: <BookOpenText /> },
];
interface GithubRepo { full_name: string; private: boolean; default_branch: string; description: string }

export function ImportPage() {
  const params = useSearchParams(), router = useRouter(), client = useQueryClient(), config = useConfig(), ai = useAi(), projects = useProjects();
  const [source, setSource] = useState<Source>("folder");
  const [chosen, setChosen] = useState<string>(params.get("project") ?? "");
  const [zipFile, setZipFile] = useState<File | null>(null), [folder, setFolder] = useState<Plan | null>(null), [skippedFolders, setSkippedFolders] = useState(0);
  const [index, setIndex] = useState<File | null>(null), [indexRoot, setIndexRoot] = useState(""), [past, setPast] = useState<File | null>(null);
  const [address, setAddress] = useState(""), [branch, setBranch] = useState("");
  const [error, setError] = useState(""), [step, setStep] = useState<{ text: string; share?: number } | null>(null);
  const folderInput = useRef<HTMLInputElement>(null), stop = useRef<AbortController | null>(null);
  const limits = config.data?.limits ?? LIMITS;
  const github = useQuery({ queryKey: ["github"], queryFn: () => api.get<GithubStatus>("/github"), enabled: source === "github" });
  const mine = useQuery({ queryKey: ["github", "repositories"], queryFn: () => api.get<GithubRepo[]>("/github/repositories"), enabled: source === "github" && !!github.data?.connected });

  const list = projects.data ?? [], project = chosen || list[0]?.id || "new";
  const ready = { zip: !!zipFile, github: address.trim().length > 2, folder: !!folder?.send.length, sample: true }[source] && (!!projects.data || !!chosen); // Not before the projects are known: it would create another one.

  const takeZip = (f: File | undefined) => {
    setError("");
    if (!f) return;
    if (!/\.zip$/i.test(f.name)) return setError(say("import-page.that-is-not-a-zip-file"));
    if (f.size > limits.upload_mb << 20) return setError(say("import-page.that-file-is-the-limit-is", bytes(f.size), limits.upload_mb));
    setZipFile(f);
  };
  const takeFolder = (files: Picked[], skipped = 0) => {
    const p = plan(files, limits);
    setSkippedFolders(skipped);
    setFolder(p);
    setError(p.send.length ? "" : say("import-page.nothing-in-that-folder-can-be"));
  };
  const pickFolder = async () => {
    setError("");
    const w = window as Window & { showDirectoryPicker?: () => Promise<FileSystemDirectoryHandle> };
    if (!w.showDirectoryPicker) return folderInput.current?.click();
    const { signal } = (stop.current = new AbortController());
    try {
      const dir = await w.showDirectoryPicker();
      setStep({ text: say("import-page.reading-the-folder") });
      const got = await readDirectory(dir, (n) => { signal.throwIfAborted(); setStep({ text: say("import-page.reading-the-folder-files", num(n)) }); });
      signal.throwIfAborted();
      takeFolder(got.files, got.skippedFolders);
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) folderInput.current?.click();
    } finally { setStep(null); }
  };

  const submit = async () => {
    setError("");
    const { signal } = (stop.current = new AbortController());
    try {
      setStep({ text: say("import-page.starting") });
      let target = project;
      if (project === "new") { // Remembered, so that trying again after a failure does not create a second one.
        target = (await api.post<Project>("/projects", { name: "My first project" })).id;
        setChosen(target);
        void client.invalidateQueries({ queryKey: ["projects"] });
      }
      const base = `/projects/${target}/repositories`;
      let repo: Repo;
      if (source === "github") repo = await api.post<Repo>(`${base}/github`, { repository: address.trim(), branch: branch.trim() });
      else if (source === "sample") repo = await api.post<Repo>(`${base}/sample`);
      else {
        const form = new FormData();
        let body: Blob = zipFile!, name = zipFile?.name ?? "";
        if (source === "folder") {
          setStep({ text: say("import-page.packing-in-your-browser"), share: 0 });
          body = await pack(folder!, (share) => { signal.throwIfAborted(); setStep({ text: say("import-page.packing-in-your-browser"), share }); });
          name = `${folder!.name}.zip`;
          if (body.size > limits.upload_mb << 20) throw new Error(say("import-page.the-packed-folder-is-above-the", bytes(body.size), limits.upload_mb));
        }
        form.set("file", body, name);
        if (index) { form.set("scip", index, index.name); form.set("scip_root", indexRoot.trim()); }
        if (past) form.set("history", past, past.name);
        form.set("source", source === "folder" ? "local" : "zip");
        repo = await upload<Repo>(`${base}/upload`, form, (share) => setStep({ text: share < 1 ? say("import-page.uploading") : say("import-page.storing"), share }), signal);
      }
      void client.invalidateQueries({ queryKey: ["projects"] });
      router.push(repoHref("repo", repo.id));
    } catch (e) {
      setStep(null);
      if (!(e instanceof DOMException && e.name === "AbortError")) setError(message(e));
    }
  };

  return (
    <Page title={say("import-page.add-a-repository")} about={say("import-page.repoclew-reads-a-copy-of-the")}>
      <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0">
      <Step n={1}>{say("import-page.where-is-the-code")}</Step>
      <div role="tablist" aria-label={say("import-page.source")} onKeyDown={arrows()} className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {SOURCES.map((s) => (
          <button key={s.id} type="button" role="tab" id={`tab-${s.id}`} aria-controls="source-panel" aria-selected={source === s.id} tabIndex={source === s.id ? 0 : -1} data-testid={`import-tab-${s.id}`} disabled={!!step} onClick={() => { setSource(s.id); setError(""); }}
            className={cx("group flex flex-col items-start gap-3 rounded-xl border p-4 text-left text-[0.8125rem] transition-[background-color,border-color,box-shadow] duration-150 [&_svg]:size-5", source === s.id ? "border-text bg-bg shadow-[inset_0_0_0_1px_var(--text)] [&_svg]:text-text" : "border-line bg-bg shadow-sheet enabled:hover:border-line-strong/70 [&_svg]:text-faint")}>{s.icon}<span><span className="block font-semibold">{s.label}</span><span className="block text-xs text-muted">{s.text}</span></span></button>
        ))}
      </div>

      <Step n={2} className="mt-9">{source === "github" ? say("import-page.name-it-and-start") : say("import-page.choose-it-and-start")}</Step>
      <div id="source-panel" role="tabpanel" aria-labelledby={`tab-${source}`} className="sheet grid gap-6 p-6 sm:p-7">
        {source === "zip" && (
          <label onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); takeZip(e.dataTransfer.files[0]); }}
            className="flex min-h-36 cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-line-strong bg-panel px-4 py-10 text-center transition-colors hover:border-text hover:bg-hover/60 has-focus-visible:outline-2 has-focus-visible:outline-marker-text">
            <input type="file" accept=".zip,application/zip" className="sr-only" data-testid="import-zip-input" onChange={(e) => takeZip(e.target.files?.[0])} />
            <FileArchive aria-hidden className="mb-2 size-6 text-faint" />{zipFile ? <><span className="font-medium break-all">{zipFile.name}</span><span className="text-xs text-muted">{rich("import-page.choose-or-drop-another-to-replace", bytes(zipFile.size))}</span></> : <><span className="font-medium">{say("import-page.choose-a-zip-file-or-drop")}</span><span className="text-xs text-muted">{rich("import-page.up-to-mb", limits.upload_mb)}</span></>}
          </label>
        )}
        {source === "folder" && (
          <div>
            <input ref={folderInput} type="file" multiple hidden data-testid="import-folder-input" {...{ webkitdirectory: "" }} onChange={(e) => takeFolder([...(e.target.files ?? [])].map((file) => ({ path: file.webkitRelativePath || file.name, file })))} />
            <Button size="lg" onClick={() => void pickFolder()} disabled={!!step}><FolderOpen className="size-4" />{folder ? say("import-page.choose-another-folder") : say("import-page.choose-a-folder")}</Button>
            <p className="mt-3 max-w-prose text-[0.8125rem] text-muted">{say("import-page.your-browser-reads-the-folder-leaves")}</p>
            {folder && <LeftOut plan={folder} skippedFolders={skippedFolders} />}
          </div>
        )}
        {source === "github" && (
          <div className="grid gap-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_12rem]">
              <Field label={say("import-page.repository")} htmlFor="gh-repo" hint={say("import-page.owner-name-or-the-address-from")}><Input id="gh-repo" data-testid="import-github-input" placeholder="owner/name" value={address} onChange={(e) => setAddress(e.target.value)} list="gh-mine" spellCheck={false} autoCapitalize="none" /></Field>
              <Field label={say("import-page.branch")} htmlFor="gh-branch" hint={say("import-page.empty-means-the-default-one")}><Input id="gh-branch" data-testid="import-github-branch" value={branch} onChange={(e) => setBranch(e.target.value)} spellCheck={false} /></Field>
            </div>
            <datalist id="gh-mine">{mine.data?.map((r) => <option key={r.full_name} value={r.full_name}>{r.description}</option>)}</datalist>
            {github.isError ? <p className="text-[0.8125rem] text-muted">{rich("import-page.whether-github-is-connected-could-not", <button type="button" className="rounded-sm text-text underline underline-offset-3" onClick={() => void github.refetch()}>{say("import-page.check-again")}</button>)}</p> : github.data?.connected ? <p className="text-[0.8125rem] text-muted">{rich("import-page.connected-as", github.data.login, mine.data ? say("import-page.start-typing-to-choose-from-your", plural(mine.data.length, "repository", "repositories")) : mine.isError ? say("import-page.your-repositories-could-not-be-listed") : "")}</p>
              : <p className="text-[0.8125rem] text-muted">{rich("import-page.public-repositories-work-without-an-account", <Link className="text-text underline underline-offset-3" href="/app/settings/#github">{say("import-page.connect-github-in-settings")}</Link>)}</p>}
          </div>
        )}
        {source === "sample" && <p className="max-w-prose text-muted">{say("import-page.bookshop-is-a-26-file-example")}</p>}

        {(source === "zip" || source === "folder") && (
          <details className="text-[0.8125rem]" data-testid="import-history">
            <summary className="w-fit rounded-sm text-muted hover:text-text">{say("import-page.add-the-git-history")}</summary>
            <div className="mt-3 grid max-w-xl gap-3 border-l border-line pl-4">
              <p className="text-muted">{say("import-page.it-shows-which-files-change-most")}</p>
              <HistoryCommand />
              <Field label={say("import-page.history-file")} htmlFor="history" hint={past ? bytes(past.size) : say("import-page.the-history-txt-that-the-command")}><input id="history" type="file" accept=".txt" data-testid="import-history-input" onChange={(e) => setPast(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
            </div>
          </details>
        )}
        {(source === "zip" || source === "folder") && (
          <details className="text-[0.8125rem]" data-testid="import-index">
            <summary className="w-fit rounded-sm text-muted hover:text-text">{say("import-page.add-a-compiler-index-scip")}</summary>
            <div className="mt-3 grid max-w-md gap-3 border-l border-line pl-4">
              <p className="text-muted">{say("import-page.few-projects-need-this-if-you")}</p>
              <Field label={say("import-page.index-file")} htmlFor="scip" hint={index ? bytes(index.size) : say("import-page.usually-called-index-scip")}><input id="scip" type="file" accept=".scip" data-testid="import-scip-input" onChange={(e) => setIndex(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
              <Field label={say("import-page.folder-it-was-made-in")} htmlFor="scip-root" hint={say("import-page.inside-the-project-such-as-web")}><Input id="scip-root" data-testid="import-scip-root" value={indexRoot} onChange={(e) => setIndexRoot(e.target.value)} spellCheck={false} autoCapitalize="none" /></Field>
            </div>
          </details>
        )}
        <div className="grid max-w-sm gap-1.5">
          <label htmlFor="project" className="text-[0.8125rem] font-medium">{say("import-page.project")}</label>
          <select id="project" data-testid="import-project" className={selectClass} value={project} onChange={(e) => setChosen(e.target.value)} disabled={!!step}>
            {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {!list.length && <option value={project}>{projects.data ? say("import-page.my-first-project-will-be-created") : projects.isError ? say("import-page.your-projects-could-not-be-loaded") : say("import-page.loading-your-projects")}</option>}
          </select>
        </div>
        {projects.isError && !projects.data && <ErrorState title={say("import-page.your-projects-could-not-be-loaded")} error={projects.error} onRetry={() => void projects.refetch()} />}

        {error && <p role="alert" data-testid="import-error" className="rounded-lg border border-danger/30 bg-danger-wash px-3 py-2 text-[0.8125rem]">{error}</p>}
        {step ? (
          <div role="status">
            <div className="flex items-center justify-between text-[0.8125rem]"><span>{step.text}</span>{(source === "zip" || source === "folder") && <Button size="sm" variant="ghost" onClick={() => stop.current?.abort()}>{say("import-page.stop")}</Button>}</div>
            <div className="mt-1 h-1 overflow-hidden rounded-full bg-hover"><div className={cx("h-full rounded-full bg-thread transition-[width]", step.share === undefined && "w-1/4 animate-pulse-soft")} style={step.share === undefined ? undefined : { width: `${step.share * 100}%` }} /></div>
          </div>
        ) : <div><Button variant="primary" size="lg" disabled={!ready} onClick={() => void submit()} data-testid="import-submit">{source === "sample" ? say("import-page.import-the-sample") : say("import-page.import-and-index")}</Button></div>}
      </div>

      </div>
      <aside className="grid content-start gap-7 text-[0.8125rem] leading-relaxed text-muted lg:sticky lg:top-16 lg:self-start lg:border-l lg:border-line lg:pl-8">
        <div><h2 className="mb-2 font-semibold text-text">{say("import-page.what-happens-next")}</h2>
          <ol className="grid gap-2.5">{[say("import-page.it-is-read-here-file-by"), say("import-page.files-functions-and-requests-are-connected"), say("import-page.you-get-an-overview-lessons-a")].map((t, n) => <li key={t} className="flex gap-2.5"><span aria-hidden className="mt-0.5 flex size-4.5 shrink-0 items-center justify-center rounded-full border border-line-strong text-2xs font-medium tabular-nums">{n + 1}</span><span>{t}</span></li>)}</ol></div>
        <div><h2 className="mb-1.5 font-semibold text-text">{say("import-page.what-is-left-out")}</h2><p>{rich("import-page.dependencies-such-as-node-modules-version", limits.file_mb, num(limits.files))}</p></div>
        <div><h2 className="mb-1.5 font-semibold text-text">{say("import-page.where-it-goes")}</h2><p>{rich("import-page.the-source-is-stored-on-this", ai.configured ? say("import-page.nothing-is-sent-to-unless-you", ai.all) : say("import-page.you-have-no-ai-provider-set"))}</p></div>
      </aside>
      </div>
    </Page>
  );
}

const Step = ({ n, children, className }: { n: number; children: ReactNode; className?: string }) => (
  <h2 className={cx("mb-3 flex items-center gap-2.5 text-[0.9375rem] font-semibold", className)}><span aria-hidden className="flex size-6 items-center justify-center rounded-full border-2 border-thread text-xs tabular-nums">{n}</span>{children}</h2>
);

function LeftOut({ plan: p, skippedFolders }: { plan: Plan; skippedFolders: number }) {
  const left = Object.entries(p.left) as [Reason, { count: number; examples: string[] }][];
  return (
    <div className="mt-4 rounded-lg border border-line bg-panel" data-testid="import-left-out">
      <p className="px-4 py-3">{rich("import-page.will-be-uploaded", <span className="font-medium">{p.name}</span>, plural(p.send.length, "file"), bytes(p.bytes))}</p>
      {(left.length > 0 || skippedFolders > 0) && (
        <dl className="border-t border-line px-4 py-3 text-[0.8125rem]">
          <dt className="mb-1 text-muted">{say("import-page.staying-on-this-computer")}</dt>
          {left.map(([why, { count, examples }]) => <dd key={why} className="flex gap-3 py-0.5"><span className="w-14 shrink-0 text-right tabular-nums">{num(count)}</span><span className="min-w-0"><span>{REASONS[why]}</span> <span className="block truncate font-mono text-xs text-faint">{examples.join(", ")}</span></span></dd>)}
          {skippedFolders > 0 && <dd className="flex gap-3 py-0.5"><span className="w-14 shrink-0 text-right tabular-nums">{num(skippedFolders)}</span><span>{rich("import-page.of-dependencies-or-build-output-not", skippedFolders === 1 ? say("import-page.whole-folder") : say("import-page.whole-folders"))}</span></dd>}
        </dl>
      )}
    </div>
  );
}

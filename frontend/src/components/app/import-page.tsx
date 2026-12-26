"use client";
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
  { id: "folder", label: "Folder", text: "On this computer", icon: <FolderOpen /> }, { id: "zip", label: "ZIP file", text: "Packed already", icon: <FileArchive /> }, { id: "github", label: "GitHub", text: "Public or private", icon: <GitBranch /> }, { id: "sample", label: "Sample", text: "To look around", icon: <BookOpenText /> },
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
    if (!/\.zip$/i.test(f.name)) return setError("That is not a ZIP file. To import a folder without packing it, choose Folder.");
    if (f.size > limits.upload_mb << 20) return setError(`That file is ${bytes(f.size)}. The limit is ${limits.upload_mb} MB. Choosing the folder instead leaves out dependencies and build output.`);
    setZipFile(f);
  };
  const takeFolder = (files: Picked[], skipped = 0) => {
    const p = plan(files, limits);
    setSkippedFolders(skipped);
    setFolder(p);
    setError(p.send.length ? "" : "Nothing in that folder can be explained: it holds only files that are left out.");
  };
  const pickFolder = async () => {
    setError("");
    const w = window as Window & { showDirectoryPicker?: () => Promise<FileSystemDirectoryHandle> };
    if (!w.showDirectoryPicker) return folderInput.current?.click();
    const { signal } = (stop.current = new AbortController());
    try {
      const dir = await w.showDirectoryPicker();
      setStep({ text: "Reading the folder" });
      const got = await readDirectory(dir, (n) => { signal.throwIfAborted(); setStep({ text: `Reading the folder: ${num(n)} files` }); });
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
      setStep({ text: "Starting" });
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
          setStep({ text: "Packing in your browser", share: 0 });
          body = await pack(folder!, (share) => { signal.throwIfAborted(); setStep({ text: "Packing in your browser", share }); });
          name = `${folder!.name}.zip`;
          if (body.size > limits.upload_mb << 20) throw new Error(`The packed folder is ${bytes(body.size)}, above the ${limits.upload_mb} MB limit. Choose a smaller part of the project.`);
        }
        form.set("file", body, name);
        if (index) { form.set("scip", index, index.name); form.set("scip_root", indexRoot.trim()); }
        if (past) form.set("history", past, past.name);
        form.set("source", source === "folder" ? "local" : "zip");
        repo = await upload<Repo>(`${base}/upload`, form, (share) => setStep({ text: share < 1 ? "Uploading" : "Storing", share }), signal);
      }
      void client.invalidateQueries({ queryKey: ["projects"] });
      router.push(repoHref("repo", repo.id));
    } catch (e) {
      setStep(null);
      if (!(e instanceof DOMException && e.name === "AbortError")) setError(message(e));
    }
  };

  return (
    <Page narrow title="Add a repository" about="RepoClew reads a copy of the source. It never runs it, and never changes your files.">
      <div role="tablist" aria-label="Source" onKeyDown={arrows()} className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {SOURCES.map((s) => (
          <button key={s.id} type="button" role="tab" id={`tab-${s.id}`} aria-controls="source-panel" aria-selected={source === s.id} tabIndex={source === s.id ? 0 : -1} data-testid={`import-tab-${s.id}`} disabled={!!step} onClick={() => { setSource(s.id); setError(""); }}
            className={cx("group flex flex-col items-start gap-3 rounded-xl border p-4 text-left text-[0.8125rem] transition-[background-color,border-color,box-shadow] duration-150 [&_svg]:size-5", source === s.id ? "border-text bg-bg shadow-[inset_0_0_0_1px_var(--text)] [&_svg]:text-text" : "border-line bg-bg shadow-sheet enabled:hover:border-line-strong/70 [&_svg]:text-faint")}>{s.icon}<span><span className="block font-semibold">{s.label}</span><span className="block text-xs text-muted">{s.text}</span></span></button>
        ))}
      </div>

      <div id="source-panel" role="tabpanel" aria-labelledby={`tab-${source}`} className="sheet mt-4 grid gap-6 p-6 sm:p-7">
        {source === "zip" && (
          <label onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); takeZip(e.dataTransfer.files[0]); }}
            className="flex min-h-36 cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-line-strong bg-panel px-4 py-10 text-center transition-colors hover:border-text hover:bg-hover/60 has-focus-visible:outline-2 has-focus-visible:outline-marker-text">
            <input type="file" accept=".zip,application/zip" className="sr-only" data-testid="import-zip-input" onChange={(e) => takeZip(e.target.files?.[0])} />
            <FileArchive aria-hidden className="mb-2 size-6 text-faint" />{zipFile ? <><span className="font-medium break-all">{zipFile.name}</span><span className="text-xs text-muted">{bytes(zipFile.size)}. Choose or drop another to replace it.</span></> : <><span className="font-medium">Choose a ZIP file, or drop it here</span><span className="text-xs text-muted">Up to {limits.upload_mb} MB</span></>}
          </label>
        )}
        {source === "folder" && (
          <div>
            <input ref={folderInput} type="file" multiple hidden data-testid="import-folder-input" {...{ webkitdirectory: "" }} onChange={(e) => takeFolder([...(e.target.files ?? [])].map((file) => ({ path: file.webkitRelativePath || file.name, file })))} />
            <Button size="lg" onClick={() => void pickFolder()} disabled={!!step}><FolderOpen className="size-4" />{folder ? "Choose another folder" : "Choose a folder"}</Button>
            <p className="mt-3 max-w-prose text-[0.8125rem] text-muted">Your browser reads the folder, leaves out what is not needed and packs the rest. Only the packed files are uploaded, and the choice is shown to you first.</p>
            {folder && <LeftOut plan={folder} skippedFolders={skippedFolders} />}
          </div>
        )}
        {source === "github" && (
          <div className="grid gap-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_12rem]">
              <Field label="Repository" htmlFor="gh-repo" hint="owner/name, or the address from your browser"><Input id="gh-repo" data-testid="import-github-input" placeholder="owner/name" value={address} onChange={(e) => setAddress(e.target.value)} list="gh-mine" spellCheck={false} autoCapitalize="none" /></Field>
              <Field label="Branch" htmlFor="gh-branch" hint="Empty means the default one"><Input id="gh-branch" data-testid="import-github-branch" value={branch} onChange={(e) => setBranch(e.target.value)} spellCheck={false} /></Field>
            </div>
            <datalist id="gh-mine">{mine.data?.map((r) => <option key={r.full_name} value={r.full_name}>{r.description}</option>)}</datalist>
            {github.isError ? <p className="text-[0.8125rem] text-muted">Whether GitHub is connected could not be checked. Public repositories can still be imported. <button type="button" className="rounded-sm text-text underline underline-offset-3" onClick={() => void github.refetch()}>Check again</button></p> : github.data?.connected ? <p className="text-[0.8125rem] text-muted">Connected as {github.data.login}. {mine.data ? `Start typing to choose from your ${plural(mine.data.length, "repository", "repositories")}.` : mine.isError ? "Your repositories could not be listed, but you can type the name." : ""}</p>
              : <p className="text-[0.8125rem] text-muted">Public repositories work without an account. For private ones, <Link className="text-text underline underline-offset-3" href="/app/settings/#github">connect GitHub in settings</Link>.</p>}
          </div>
        )}
        {source === "sample" && <p className="max-w-prose text-muted">Bookshop is a 26-file example: a React interface, a FastAPI backend and a database. It is imported exactly like your own code, so everything you see works the same way on a real project.</p>}

        {(source === "zip" || source === "folder") && (
          <details className="text-[0.8125rem]" data-testid="import-history">
            <summary className="w-fit rounded-sm text-muted hover:text-text">Add the Git history</summary>
            <div className="mt-3 grid max-w-xl gap-3 border-l border-line pl-4">
              <p className="text-muted">It shows which files change most, who knows them and which ones change together. Run this in the folder of the project. It writes one text file with names, dates and numbers of lines, and no code.</p>
              <HistoryCommand />
              <Field label="History file" htmlFor="history" hint={past ? bytes(past.size) : "The history.txt that the command wrote"}><input id="history" type="file" accept=".txt" data-testid="import-history-input" onChange={(e) => setPast(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
            </div>
          </details>
        )}
        {(source === "zip" || source === "folder") && (
          <details className="text-[0.8125rem]" data-testid="import-index">
            <summary className="w-fit rounded-sm text-muted hover:text-text">Add a compiler index (SCIP)</summary>
            <div className="mt-3 grid max-w-md gap-3 border-l border-line pl-4">
              <p className="text-muted">Few projects need this. If you already make an index with a tool such as scip-typescript or scip-python, its links are more certain than ours and replace them for this version.</p>
              <Field label="Index file" htmlFor="scip" hint={index ? bytes(index.size) : "Usually called index.scip"}><input id="scip" type="file" accept=".scip" data-testid="import-scip-input" onChange={(e) => setIndex(e.target.files?.[0] ?? null)} className="block w-full text-xs file:mr-3 file:h-7 file:rounded-md file:border file:border-line file:bg-raised file:px-2.5 file:text-xs file:text-text" /></Field>
              <Field label="Folder it was made in" htmlFor="scip-root" hint="Inside the project, such as web. Empty means the top"><Input id="scip-root" data-testid="import-scip-root" value={indexRoot} onChange={(e) => setIndexRoot(e.target.value)} spellCheck={false} autoCapitalize="none" /></Field>
            </div>
          </details>
        )}
        <div className="grid max-w-sm gap-1.5">
          <label htmlFor="project" className="text-[0.8125rem] font-medium">Project</label>
          <select id="project" data-testid="import-project" className={selectClass} value={project} onChange={(e) => setChosen(e.target.value)} disabled={!!step}>
            {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {!list.length && <option value={project}>{projects.data ? "My first project (will be created)" : projects.isError ? "Your projects could not be loaded" : "Loading your projects"}</option>}
          </select>
        </div>
        {projects.isError && !projects.data && <ErrorState title="Your projects could not be loaded" error={projects.error} onRetry={() => void projects.refetch()} />}

        {error && <p role="alert" data-testid="import-error" className="rounded-lg border border-danger/30 bg-danger-wash px-3 py-2 text-[0.8125rem]">{error}</p>}
        {step ? (
          <div role="status">
            <div className="flex items-center justify-between text-[0.8125rem]"><span>{step.text}</span>{(source === "zip" || source === "folder") && <Button size="sm" variant="ghost" onClick={() => stop.current?.abort()}>Stop</Button>}</div>
            <div className="mt-1 h-1 overflow-hidden rounded-full bg-hover"><div className={cx("h-full rounded-full bg-thread transition-[width]", step.share === undefined && "w-1/4 animate-pulse-soft")} style={step.share === undefined ? undefined : { width: `${step.share * 100}%` }} /></div>
          </div>
        ) : <div><Button variant="primary" size="lg" disabled={!ready} onClick={() => void submit()} data-testid="import-submit">{source === "sample" ? "Import the sample" : "Import and index"}</Button></div>}
      </div>

      <div className="mt-10 grid grid-cols-1 gap-8 text-[0.8125rem] leading-relaxed text-muted sm:grid-cols-2">
        <div><h2 className="mb-1.5 font-semibold text-text">What is left out</h2><p>Dependencies such as node_modules, version control data, lock files, images and other binaries, and files that usually hold secrets, such as .env and private keys. Folders such as build, dist, bin or vendor are left out only when their contents show that a tool filled them; your own code in them is kept. Files above {limits.file_mb} MB are listed but not read. At most {num(limits.files)} files are kept.</p></div>
        <div><h2 className="mb-1.5 font-semibold text-text">Where it goes</h2><p>The source is stored on this RepoClew server, readable only through your account, until you delete the repository. {ai.configured ? `Nothing is sent to ${ai.all} unless you switch AI on for the repository.` : "You have no AI provider set up, so nothing is sent anywhere else."}</p></div>
      </div>
    </Page>
  );
}

function LeftOut({ plan: p, skippedFolders }: { plan: Plan; skippedFolders: number }) {
  const left = Object.entries(p.left) as [Reason, { count: number; examples: string[] }][];
  return (
    <div className="mt-4 rounded-lg border border-line bg-panel" data-testid="import-left-out">
      <p className="px-4 py-3"><span className="font-medium">{p.name}</span>: {plural(p.send.length, "file")}, {bytes(p.bytes)} will be uploaded.</p>
      {(left.length > 0 || skippedFolders > 0) && (
        <dl className="border-t border-line px-4 py-3 text-[0.8125rem]">
          <dt className="mb-1 text-muted">Staying on this computer</dt>
          {left.map(([why, { count, examples }]) => <dd key={why} className="flex gap-3 py-0.5"><span className="w-14 shrink-0 text-right tabular-nums">{num(count)}</span><span className="min-w-0"><span>{REASONS[why]}</span> <span className="block truncate font-mono text-xs text-faint">{examples.join(", ")}</span></span></dd>)}
          {skippedFolders > 0 && <dd className="flex gap-3 py-0.5"><span className="w-14 shrink-0 text-right tabular-nums">{num(skippedFolders)}</span><span>{skippedFolders === 1 ? "whole folder" : "whole folders"} of dependencies or build output, not opened at all</span></dd>}
        </dl>
      )}
    </div>
  );
}

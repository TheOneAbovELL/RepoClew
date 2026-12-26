"use client";
import { rich, say, word } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpenText, FileArchive, FolderOpen, FolderPlus, GitBranch, MoreHorizontal, Pencil, Plus, Trash2, Users } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ButtonLink, Empty, ErrorState, Field, IconButton, IconLink, Input, Skeleton } from "@/components/ui/basic";
import { IconTile, PAGE_ICON } from "@/components/ui/glyph";
import { Confirm, Dialog, Menu, toast, toastError, type MenuEntry } from "@/components/ui/overlay";
import { api, message } from "@/lib/api";
import { ago, num, sourceName, wasCancelled } from "@/lib/format";
import { busy, useProjects } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import type { Project, Repo } from "@/lib/types";
import { LanguageBar } from "./language-bar";
import { People } from "./members";
import { Page } from "./shell";

export function DashboardPage() {
  const projects = useProjects(), router = useRouter(), client = useQueryClient();
  const [form, setForm] = useState<{ open: boolean; project?: Project }>({ open: false });
  const [people, setPeople] = useState<Project | null>(null);
  const [removing, setRemoving] = useState<Project | null>(null), [trying, setTrying] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["projects"] });
  const all = projects.data ?? [];
  const recent = all.flatMap((p) => p.repositories.map((r) => ({ r, p }))).filter((x) => x.r.last_opened_at && x.r.version).sort((a, b) => b.r.last_opened_at!.localeCompare(a.r.last_opened_at!)).slice(0, 4);

  // An editor knows the name of a repository and not its id. Its link opens the place in the newest one with that name.
  const asked = useSearchParams(), named = asked.get("name"), target = named ? all.flatMap((p) => p.repositories).filter((r) => r.name === named).at(-1) : undefined;
  useEffect(() => { if (target) router.replace(codeHref(target.id, asked.get("path") ?? "", Number(asked.get("line")) || undefined)); }, [target, asked, router]);

  const trySample = async (into?: Project) => {
    setTrying(true);
    try {
      const p = into ?? all.find((p) => p.role !== "reader") ?? (await api.post<Project>("/projects", { name: "My first project" }));
      const r = await api.post<Repo>(`/projects/${p.id}/repositories/sample`);
      await refresh();
      router.push(repoHref("repo", r.id));
    } catch (e) { toastError(e); setTrying(false); }
  };

  return (
    <Page title={say("dashboard-page.projects")} about={all.length ? undefined : say("dashboard-page.a-project-groups-the-repositories-that")} wide
      actions={all.length > 0 && <><Button onClick={() => setForm({ open: true })} data-testid="new-project"><FolderPlus className="size-4" />{say("dashboard-page.new-project")}</Button><ButtonLink variant="primary" href="/app/import/" data-testid="add-repository"><Plus className="size-4" />{say("dashboard-page.add-a-repository")}</ButtonLink></>}>
      {projects.isPending ? <div className="grid gap-3" role="status" aria-label={say("dashboard-page.loading-projects")}><Skeleton className="h-6 w-40" /><Skeleton className="h-18 rounded-xl" /><Skeleton className="h-18 rounded-xl" /></div>
        : projects.isError ? <ErrorState error={projects.error} onRetry={() => void projects.refetch()} />
        : all.length === 0 ? (
          <>
          <div className="sheet grid grid-cols-1 divide-line max-md:divide-y md:grid-cols-2 md:divide-x">
            <div className="p-7 sm:p-9">
              <IconTile icon={FolderOpen} className="mb-5 size-11 [&_svg]:size-5" />
              <h2 className="text-lg font-semibold tracking-[-0.012em]">{say("dashboard-page.start-with-your-own-code")}</h2>
              <p className="mt-1 max-w-prose text-muted">{say("dashboard-page.import-a-zip-a-github-repository")}</p>
              <div className="mt-6 flex flex-wrap gap-2"><ButtonLink href="/app/import/" variant="primary" data-testid="add-repository"><Plus className="size-4" />{say("dashboard-page.add-a-repository")}</ButtonLink><Button onClick={() => setForm({ open: true })} data-testid="new-project">{say("dashboard-page.create-an-empty-project")}</Button></div>
            </div>
            <div className="bg-panel p-7 sm:p-9">
              <IconTile icon={BookOpenText} className="mb-5 size-11 [&_svg]:size-5" />
              <h2 className="text-lg font-semibold tracking-[-0.012em]">{say("dashboard-page.or-look-around-first")}</h2>
              <p className="mt-1 max-w-prose text-muted">{say("dashboard-page.bookshop-is-a-small-example-with")}</p>
              <Button className="mt-6" busy={trying} onClick={() => void trySample()} data-testid="import-sample">{say("dashboard-page.open-the-sample")}</Button>
            </div>
          </div>
          <HowItGoes />
          </>
        ) : (
          <>
            {recent.length > 1 && (
              <section className="mb-10">
                <h2 className="mb-3 text-[0.8125rem] font-medium text-muted">{say("dashboard-page.recently-opened")}</h2>
                <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">{recent.map(({ r, p }) => <li key={r.id}><Link href={repoHref("workspace", r.id)} className="flex items-center gap-3 rounded-lg border border-line bg-bg px-3 py-2.5 transition-colors duration-150 hover:border-line-strong/70 hover:bg-hover/60"><PAGE_ICON.workspace aria-hidden className="size-4 shrink-0 text-faint" /><span className="min-w-0"><span className="block truncate text-[0.8125rem] font-medium">{r.name}</span><span className="block truncate text-xs text-faint">{p.name}, {ago(r.last_opened_at)}</span></span></Link></li>)}</ul>
              </section>
            )}
            <div className="grid gap-9">
              {all.map((p) => (
                <section key={p.id} data-testid="project" data-project-id={p.id}>
                  <div className="mb-2.5 flex items-center gap-3">
                    <h2 className="min-w-0 truncate text-[1.0625rem] font-semibold tracking-[-0.01em]">{p.name}</h2>
                    {p.role !== "owner" && <span className="shrink-0 text-xs text-muted">{rich("dashboard-page.shared-by", p.owner)}</span>}
                    {p.description && <p className="hidden min-w-0 truncate text-[0.8125rem] text-muted sm:block">{p.description}</p>}
                    <div className="ml-auto flex items-center gap-1">
                      {p.role !== "reader" && <ButtonLink size="sm" variant="ghost" href={`/app/import/?project=${p.id}`} data-testid="project-import"><Plus className="size-3.5" />{say("dashboard-page.add")}</ButtonLink>}
                      <Menu trigger={<IconButton label={say("dashboard-page.options-for", p.name)} data-testid="project-menu"><MoreHorizontal className="size-4" /></IconButton>} items={[
                        { label: p.role === "owner" ? say("dashboard-page.share-with-people") : say("dashboard-page.people"), icon: <Users />, testid: "project-share", onSelect: () => setPeople(p) }, ...(p.role !== "owner" ? [] : ["line",
                        { label: say("dashboard-page.rename-or-describe"), icon: <Pencil />, testid: "project-rename", onSelect: () => setForm({ open: true, project: p }) }, "line",
                        { label: say("dashboard-page.delete-project"), icon: <Trash2 />, danger: true, testid: "project-delete", onSelect: () => setRemoving(p) }] satisfies MenuEntry[]),
                      ]} />
                    </div>
                  </div>
                  {p.repositories.length === 0 ? <Empty className="sheet px-5" title={say("dashboard-page.no-repositories-yet")}>{rich("dashboard-page.add-one-to-start-reading-it", <Link className="text-text underline underline-offset-3" href={`/app/import/?project=${p.id}`}>{say("dashboard-page.choose-a-source")}</Link>, !all.some((x) => x.repositories.length) && <>{rich("dashboard-page.or-to-look-around-first", <button type="button" disabled={trying} data-testid="import-sample" onClick={() => void trySample(p)} className="rounded-sm text-text underline underline-offset-3">{say("dashboard-page.open-the-sample-2")}</button>)}</>)}</Empty>
                    : <ul className="sheet divide-y divide-line">{p.repositories.map((r) => <RepoRow key={r.id} repo={r} />)}</ul>}
                </section>
              ))}
            </div>
          </>
        )}
      {people && <People project={people} open onClose={() => setPeople(null)} />}
      <ProjectForm key={`${form.project?.id}-${form.open}`} open={form.open} project={form.project} onClose={() => setForm({ open: false })} onSaved={() => void refresh()} />
      <Confirm open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title={say("dashboard-page.delete", removing?.name ?? "project")} action={say("dashboard-page.delete-project")} type={removing?.repositories.length ? removing.name : undefined}
        onConfirm={async () => { await api.del(`/projects/${removing!.id}`); await refresh(); toast(say("dashboard-page.project-deleted"), "success"); }}>
        {removing?.repositories.length ? say("dashboard-page.this-removes-from-this-server-with", removing.repositories.length === 1 ? "its repository" : `its ${removing.repositories.length} repositories`) : say("dashboard-page.the-project-is-empty-this-cannot")}
      </Confirm>
    </Page>
  );
}

/** What happens, for somebody who has not seen it yet. */
function HowItGoes() {
  const steps = [[say("dashboard-page.add-your-code"), say("dashboard-page.a-folder-a-zip-file-a")], [say("dashboard-page.repoclew-reads-it"), say("dashboard-page.it-never-runs-your-code-it")], [say("dashboard-page.you-understand-it"), say("dashboard-page.start-with-the-overview-then-follow")]];
  return (
    <section className="mt-10">
      <h2 className="mb-4 font-display text-[1.1875rem] font-semibold">{say("dashboard-page.how-it-goes")}</h2>
      <ol className="grid gap-6 md:grid-cols-3 md:gap-8">{steps.map(([title, text], i) => (
        <li key={title} className="relative pt-9 before:absolute before:top-3 before:-right-4 before:left-8 before:h-0.5 before:rounded-full before:bg-line max-md:before:hidden md:last:before:hidden">
          <span aria-hidden className="absolute top-0 left-0 flex size-6.5 items-center justify-center rounded-full border-2 border-thread text-xs font-semibold tabular-nums">{i + 1}</span>
          <h3 className="font-semibold">{title}</h3><p className="mt-0.5 max-w-prose text-[0.875rem] text-muted">{text}</p>
        </li>
      ))}</ol>
    </section>
  );
}

const SOURCE = { github: GitBranch, zip: FileArchive, local: FolderOpen, sample: BookOpenText } as const;

/** The whole row opens the overview. What stands at its end leads straight to learning, the code and the map. */
function RepoRow({ repo: r }: { repo: Repo }) {
  const working = busy(r.job?.status), failed = r.job?.status === "failed";
  return (
    <li className="group relative grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-3 px-4 py-4 transition-colors duration-150 hover:bg-hover/60 sm:grid-cols-[auto_minmax(0,1.3fr)_minmax(0,1fr)_5.5rem_4.5rem] sm:gap-x-5 sm:px-5 lg:grid-cols-[auto_minmax(0,1.2fr)_minmax(0,1fr)_6rem_15.5rem]" data-testid="repo-row" data-repo-id={r.id}>
        <IconTile icon={SOURCE[r.source as keyof typeof SOURCE] ?? FolderOpen} className="size-10" />
        <Link href={repoHref("repo", r.id)} className="min-w-0 outline-none after:absolute after:inset-0 focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-marker-text"><span className="block truncate text-[0.9375rem] font-medium">{r.name}</span><span className="block truncate text-xs text-muted">{sourceName(r)}</span></Link>
        <div className="col-span-3 row-start-2 min-w-0 sm:col-span-1 sm:row-start-auto">
          {working ? <div><div className="h-1 overflow-hidden rounded-full bg-hover"><div className="h-full rounded-full bg-text transition-[width]" style={{ width: `${Math.max(4, r.job!.progress * 100)}%` }} /></div><div className="mt-1 truncate text-xs text-muted">{r.job!.message}</div></div>
            : wasCancelled(r.job) ? <span className="text-xs text-muted">{say("dashboard-page.import-cancelled-open-to-start-again")}</span>
            : failed ? <span className="text-xs text-danger">{say("dashboard-page.import-failed-open-to-see-why")}</span>
            : <><LanguageBar languages={r.languages} /><div className="mt-2 truncate text-xs text-muted">{r.languages.slice(0, 3).map((l) => l.name).join(", ") || say("dashboard-page.no-code-found")}</div></>}
        </div>
        <div className="text-right text-xs text-muted tabular-nums max-sm:col-start-3 max-sm:row-start-1">{r.version ? <>{rich("dashboard-page.files-lines", num(r.counts.files), <br />, num(r.counts.lines))}</> : null}</div>
        <div className="relative z-1 flex justify-end gap-0.5 max-sm:hidden lg:gap-1.5">{r.version && <>
          <span className="flex gap-0.5 lg:hidden"><IconLink label={say("dashboard-page.read-the-code")} href={repoHref("workspace", r.id)}><PAGE_ICON.workspace className="size-4" /></IconLink><IconLink label={say("dashboard-page.see-the-map")} href={repoHref("architecture", r.id)}><PAGE_ICON.architecture className="size-4" /></IconLink></span>
          {([["learn", word("Learn")], ["workspace", word("Code")], ["architecture", word("Map")]] as const).map(([page, label]) => { const Icon = PAGE_ICON[page]; return <ButtonLink key={page} size="sm" href={repoHref(page, r.id)} aria-label={say("dashboard-page.for", label, r.name)} className="max-lg:hidden"><Icon aria-hidden className="size-3.5 text-accent" />{label}</ButtonLink>; })}
        </>}</div>
    </li>
  );
}

export function ProjectForm({ open, project, onClose, onSaved }: { open: boolean; project?: Project; onClose: () => void; onSaved: (p: Project) => void }) {
  const [error, setError] = useState(""), [saving, setSaving] = useState(false);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title={project ? say("dashboard-page.edit-project") : say("dashboard-page.new-project")}>
      <form className="grid gap-4" onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget), body = { name: String(f.get("name")).trim(), description: String(f.get("description")).trim() };
        if (!body.name) return setError(say("dashboard-page.give-the-project-a-name"));
        setSaving(true);
        try { onSaved(await (project ? api.patch<Project>(`/projects/${project.id}`, body) : api.post<Project>("/projects", body))); onClose(); } catch (err) { setError(message(err)); setSaving(false); }
      }}>
        <Field label={say("dashboard-page.name")} htmlFor="p-name" error={error || undefined}><Input id="p-name" name="name" defaultValue={project?.name} maxLength={120} data-testid="project-name" /></Field>
        <Field label={say("dashboard-page.description")} htmlFor="p-about" hint={say("dashboard-page.optional")}><Input id="p-about" name="description" defaultValue={project?.description} maxLength={600} data-testid="project-description" /></Field>
        <div className="flex justify-end gap-2"><Button onClick={onClose}>{say("dashboard-page.cancel")}</Button><Button type="submit" variant="primary" busy={saving} data-testid="project-save">{project ? say("dashboard-page.save") : say("dashboard-page.create-project")}</Button></div>
      </form>
    </Dialog>
  );
}

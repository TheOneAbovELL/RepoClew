"use client";
import { say, word } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronRight, ChevronsUpDown, Keyboard, LogOut, Search, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { ErrorState, IconLink, Keys } from "@/components/ui/basic";
import { Logo, Mark } from "@/components/ui/logo";
import { Menu, toastError } from "@/components/ui/overlay";
import { SymbolMenu } from "@/components/ui/symbol-menu";
import { api, ApiError } from "@/lib/api";
import { cx } from "@/lib/cx";
import { isLevel, local, useMe, useMedia, usePrefs, useProjects, useRepo, useRepoId, useSignedOutRedirect } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { onLeave } from "@/lib/workspace";
import { Palette, useCommands } from "./palette";
import { ThemeToggle } from "./theme-toggle";

const TABS = [["repo", word("Overview"), "nav-overview"], ["workspace", word("Code"), "nav-workspace"], ["architecture", word("Architecture"), "nav-architecture"], ["learn", word("Learn"), "nav-learn"], ["docs", word("Docs"), "nav-docs"]] as const;

export function Shell({ children }: { children: ReactNode }) {
  const me = useMe(), repoId = useRepoId(), path = usePathname(), router = useRouter(), client = useQueryClient();
  const repo = useRepo(me.data ? repoId : ""), projects = useProjects();
  const phone = useMedia("(max-width: 767px)"), asked = useSearchParams().get("project");
  useSignedOutRedirect(me.error);
  useEffect(() => onLeave((href) => router.push(href)), [router]);
  useEffect(() => {
    const level = me.data?.preferences.default_level;
    if (isLevel(level) && !local.get("rc-level")) usePrefs.getState().setLevel(level);
  }, [me.data]);
  const signedOut = me.error instanceof ApiError && me.error.status === 401;
  if (me.isError && !signedOut && !me.data) return <div className="mx-auto max-w-lg px-4 pt-[20vh]"><ErrorState error={me.error} title={say("shell.repoclew-is-not-answering")} onRetry={() => void me.refetch()} /></div>;
  if (!me.data) return <div role="status" aria-label={say("shell.loading")} className="flex h-dvh items-center justify-center"><Mark className="size-12 animate-pulse-soft" /></div>;

  const project = projects.data?.find((p) => p.id === repo.data?.project_id);
  const full = path.startsWith("/app/workspace") || path.startsWith("/app/architecture");
  const inProject = asked ?? project?.id ?? "", home = path === "/app/" || path === "/app";
  const tab = (href: string, label: string, on: boolean, id: string) => (
    <Link key={id} href={href} aria-current={on ? "page" : undefined} data-testid={id} className={cx("relative flex h-12 shrink-0 items-center px-2.5 text-sm outline-offset-[-3px] transition-colors max-md:h-10", on ? "font-semibold text-text after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:bg-marker" : "text-muted hover:text-text")}>{label}</Link>
  );
  const places = (
    <>
      {tab("/app/", word("Projects"), home, "nav-projects")}
      {inProject && (project?.repositories.length !== 1 || !repoId) && tab(`/app/project/?project=${inProject}`, word("Project"), path.startsWith("/app/project"), "nav-project")}
    </>
  );
  const pages = repoId ? TABS.map(([page, label, id]) => tab(repoHref(page, repoId), label, path.startsWith(`/app/${page}`) || (page === "repo" && path.startsWith("/app/compare")), id)) : null;
  const switcher = repoId && (
    <Menu align="start" items={[
      { heading: project?.name ?? say("shell.repositories") },
      ...(project?.repositories ?? []).map((r) => ({ label: r.name, onSelect: () => router.push(repoHref("repo", r.id)), disabled: r.id === repoId })),
      "line", ...(project && project.repositories.length > 1 ? [{ label: say("shell.the-whole-project"), onSelect: () => router.push(`/app/project/?project=${project.id}`) }] : []), { label: say("shell.all-projects"), onSelect: () => router.push("/app/") },
    ]} trigger={
      <button type="button" className="flex h-8 min-w-0 items-center gap-1.5 rounded-md px-2 text-[0.8125rem] transition-colors hover:bg-hover data-[state=open]:bg-hover"><span className="sr-only">{say("shell.switch-repository-now")}</span>
        {project && <span className="hidden max-w-32 truncate text-muted xl:inline">{project.name} <span className="px-0.5 text-muted">/</span></span>}
        <span className="max-w-40 truncate font-semibold">{repo.data?.name ?? "…"}</span><ChevronsUpDown className="size-3.5 shrink-0 text-faint" />
      </button>} />
  );
  return (
    <div className={cx("flex flex-col", full ? "h-dvh overflow-hidden" : "min-h-dvh")}>
      <a href="#main" className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-on-primary focus:not-sr-only focus:fixed focus:top-2 focus:left-2">{say("shell.skip-to-content")}</a>
      <header data-testid="app-nav" className="sticky top-0 z-30 shrink-0 border-b border-line bg-bg">
        <div className="flex h-12 items-center gap-1 px-3 md:gap-2 md:px-4">
          <Link href="/app/" title={say("shell.projects")} aria-label={phone && repoId ? say("shell.projects") : undefined} className="flex h-8 shrink-0 items-center rounded-md px-1 md:mr-2">{phone && repoId ? <Mark /> : <Logo />}</Link>
          {phone ? switcher : (
            <nav aria-label={repoId ? say("shell.repository") : say("shell.main")} data-testid="rail" className="flex min-w-0 items-center self-stretch overflow-x-auto [scrollbar-width:none]">
              {places}
              {switcher && <span className="mx-1 flex shrink-0 items-center border-l border-line pl-2">{switcher}</span>}
              {pages}
            </nav>
          )}
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <button type="button" data-testid="open-palette" onClick={() => useCommands.setState({ open: true })} className="flex h-8 items-center gap-2 rounded-md px-2.5 text-[0.8125rem] text-muted transition-colors hover:bg-hover hover:text-text xl:border xl:border-line xl:bg-control xl:hover:bg-control-hover"><span className="sr-only">{say("shell.open-the-command-palette")}</span>
              <Search className="size-4 xl:size-3.5" /><span className="hidden pr-4 xl:inline">{say("shell.go-to-anything")}</span><Keys combo="mod+K" className="max-xl:hidden" />
            </button>
            <ThemeToggle />
            {!phone && <IconLink href="/app/settings/" label={say("shell.settings")} aria-current={path.startsWith("/app/settings") ? "page" : undefined} data-testid="nav-settings" className={cx(path.startsWith("/app/settings") && "selected text-text")}><Settings aria-hidden className="size-4" /></IconLink>}
            <Menu items={[
              { heading: <><span className="block font-medium text-text">{me.data.name || say("shell.your-account")}</span>{me.data.email}</> }, "line",
              { label: say("shell.settings"), icon: <Settings />, testid: "account-settings", onSelect: () => router.push("/app/settings/") },
              { label: say("shell.keyboard-shortcuts"), keys: "?", icon: <Keyboard />, onSelect: () => useCommands.setState({ help: true }) }, "line",
              { label: say("shell.sign-out"), icon: <LogOut />, testid: "sign-out", onSelect: () => void api.post("/auth/logout").then(() => { client.clear(); router.replace("/"); }, toastError) },
            ]} trigger={<button type="button" data-testid="account-menu" aria-label={say("shell.account")} className="ml-1 flex size-8 items-center justify-center rounded-full border border-line bg-control text-xs font-semibold uppercase transition-colors hover:bg-control-hover">{(me.data.name || me.data.email).slice(0, 1)}</button>} />
          </div>
        </div>
        {phone && repoId && <nav aria-label={say("shell.repository")} className="flex overflow-x-auto border-t border-line px-1.5 [scrollbar-width:none]">{pages}</nav>}
      </header>
      <main id="main" className={cx("flex min-w-0 flex-1 flex-col", full && "min-h-0")}>{children}</main>
      <Palette />
      <SymbolMenu />
    </div>
  );
}

/** Width and heading shared by the ordinary pages. */
export function Page({ title, about, actions, children, narrow, wide }: { title: ReactNode; about?: ReactNode; actions?: ReactNode; children: ReactNode; narrow?: boolean; /** Uses the room of a large screen. */ wide?: boolean }) {
  return (
    <div className={cx("mx-auto w-full px-4 pt-8 pb-24 sm:px-6", narrow ? "max-w-3xl" : wide ? "max-w-6xl min-[1600px]:max-w-[108rem] min-[1600px]:px-10" : "max-w-6xl")}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0"><h1 className="text-[1.375rem] leading-tight font-semibold">{title}</h1>{about && <div className="mt-1 max-w-prose text-sm text-pretty text-muted">{about}</div>}</div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="mt-6">{children}</div>
    </div>
  );
}

/** A part of the narrow column beside the main one. All of them share one sheet. */
export function Fact({ title, children, testid }: { title: string; children: ReactNode; testid?: string }) {
  return <section data-testid={testid} className="border-t border-line px-5 py-4.5 first:border-0"><h2 className="mb-2.5 text-[0.8125rem] font-semibold">{title}</h2>{children}</section>;
}

export function Section({ title, aside, children, testid, id, fold }: { title: string; aside?: ReactNode; children: ReactNode; testid?: string; id?: string; /** A name under which it is remembered that the reader closed this part. */ fold?: string }) {
  const [open, setOpen] = useState(() => !fold || !local.get(`rc-fold-${fold}`));
  const turn = () => { local.set(`rc-fold-${fold}`, open ? "1" : ""); setOpen(!open); };
  return (
    <section data-testid={testid} id={id} className="mb-10 scroll-mt-28 last:mb-0">
      <div className={cx("flex items-baseline justify-between gap-4", open && "mb-3")}>
        <h2 className="text-base font-semibold">{fold ? <button type="button" aria-expanded={open} onClick={turn} className="group -ml-5 flex items-center gap-1 rounded-sm"><ChevronRight aria-hidden className={cx("size-4 text-muted opacity-0 transition-[opacity,transform] group-hover:opacity-100 group-focus-visible:opacity-100", open ? "rotate-90" : "opacity-100")} />{title}</button> : title}</h2>
        {aside && open && <div className="text-xs text-muted">{aside}</div>}
      </div>
      {open && children}
    </section>
  );
}

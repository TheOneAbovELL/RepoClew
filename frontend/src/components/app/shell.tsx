"use client";
import { say, word } from "@/lib/say";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronsUpDown, Keyboard, LogOut, Search, Settings, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { ErrorState, Keys } from "@/components/ui/basic";
import { Logo, Mark } from "@/components/ui/logo";
import { Menu, toastError } from "@/components/ui/overlay";
import { PAGE_ICON } from "@/components/ui/glyph";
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
  if (!me.data) return <div role="status" aria-label={say("shell.loading")} className="flex h-dvh items-center justify-center"><Mark winding className="size-12" /></div>;

  const project = projects.data?.find((p) => p.id === repo.data?.project_id);
  const full = path.startsWith("/app/workspace") || path.startsWith("/app/architecture");
  const inProject = asked ?? project?.id ?? "", home = path === "/app/" || path === "/app";
  const rail = (href: string, label: string, Icon: LucideIcon, on: boolean, id: string) => (
    <Link key={id} href={href} aria-current={on ? "page" : undefined} data-testid={id} className={cx("group relative flex w-full flex-col items-center gap-1 py-1.5 text-[0.6875rem] leading-none transition-colors duration-150", on ? "font-semibold text-text before:absolute before:inset-y-1 before:left-0 before:w-0.5 before:rounded-r-full before:bg-thread after:absolute after:top-1/2 after:left-0 after:h-2.5 after:w-1.5 after:-translate-y-1/2 after:rounded-r-full after:bg-thread" : "text-muted hover:text-text")}>
      <span className={cx("flex h-8 w-12 items-center justify-center rounded-lg transition-colors duration-150", on ? "bg-raised text-accent shadow-[0_0_0_1px_var(--border),var(--lift-key)]" : "group-hover:bg-hover")}><Icon aria-hidden className="size-5" /></span>{label}
    </Link>
  );
  const nav = repoId ? (
    <nav aria-label={say("shell.repository")} className="flex min-w-0 gap-0.5 overflow-x-auto p-0.5 [scrollbar-width:none]">
      {TABS.map(([page, label, id]) => {
        const on = path.startsWith(`/app/${page}`) || (page === "repo" && path.startsWith("/app/compare")), Icon = PAGE_ICON[page];
        return <Link key={page} href={repoHref(page, repoId)} aria-current={on ? "page" : undefined} data-testid={id} className={cx("flex h-8.5 shrink-0 items-center gap-2 rounded-lg px-3 text-[0.8125rem] transition-colors duration-150 max-lg:px-2.5", on ? "bg-raised font-medium text-text shadow-[0_0_0_1px_var(--border),var(--lift-key)]" : "text-muted hover:bg-hover hover:text-text")}><Icon aria-hidden className={cx("size-4 max-lg:hidden", on ? "text-accent" : "text-faint")} />{label}</Link>;
      })}
    </nav>
  ) : null;
  return (
    <div className={cx("flex flex-col", full ? "h-dvh overflow-hidden" : "min-h-dvh")}>
      <a href="#main" className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-on-primary focus:not-sr-only focus:fixed focus:top-2 focus:left-2">{say("shell.skip-to-content")}</a>
      <header data-testid="app-nav" className="sticky top-0 z-30 shrink-0 border-b border-line bg-canvas">
        <div className="flex h-12 items-center gap-1 px-3 md:gap-3 md:px-4">
          <Link href="/app/" aria-label={say("shell.projects")} className="flex h-8 shrink-0 items-center rounded-md px-1">{phone && repoId ? <Mark /> : <Logo className="h-[1.375rem]" />}</Link>
          {repoId && (
            <Menu align="start" items={[
              { heading: project?.name ?? say("shell.repositories") },
              ...(project?.repositories ?? []).map((r) => ({ label: r.name, onSelect: () => router.push(repoHref("repo", r.id)), disabled: r.id === repoId })),
              "line", ...(project && project.repositories.length > 1 ? [{ label: say("shell.the-whole-project"), onSelect: () => router.push(`/app/project/?project=${project.id}`) }] : []), { label: say("shell.all-projects"), onSelect: () => router.push("/app/") },
            ]} trigger={
              <button type="button" className="flex h-8.5 min-w-0 items-center gap-1.5 rounded-lg px-2 text-[0.8125rem] transition-colors hover:bg-hover data-[state=open]:bg-hover"><span className="sr-only">{say("shell.switch-repository-now")}</span>
                {project && <span className="hidden max-w-32 truncate text-muted lg:inline">{project.name} <span className="px-0.5 text-line-strong">/</span></span>}
                <span className="max-w-40 truncate font-medium">{repo.data?.name ?? "…"}</span><ChevronsUpDown className="size-3.5 shrink-0 text-faint" />
              </button>} />
          )}
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <button type="button" data-testid="open-palette" onClick={() => useCommands.setState({ open: true })} className="flex h-8.5 items-center gap-2 rounded-lg px-2.5 text-[0.8125rem] text-muted transition-colors hover:bg-hover hover:text-text lg:border lg:border-line lg:bg-bg lg:shadow-key lg:hover:border-line-strong/60"><span className="sr-only">{say("shell.open-the-command-palette")}</span>
              <Search className="size-4 lg:size-3.5" /><span className="hidden pr-8 lg:inline max-xl:pr-2">{say("shell.go-to-anything")}</span><Keys combo="mod+K" className="max-lg:hidden" />
            </button>
            <ThemeToggle />
            <Menu items={[
              { heading: <><span className="block font-medium text-text">{me.data.name || say("shell.your-account")}</span>{me.data.email}</> }, "line",
              { label: say("shell.settings"), icon: <Settings />, testid: "account-settings", onSelect: () => router.push("/app/settings/") },
              { label: say("shell.keyboard-shortcuts"), keys: "?", icon: <Keyboard />, onSelect: () => useCommands.setState({ help: true }) }, "line",
              { label: say("shell.sign-out"), icon: <LogOut />, testid: "sign-out", onSelect: () => void api.post("/auth/logout").then(() => { client.clear(); router.replace("/"); }, toastError) },
            ]} trigger={<button type="button" data-testid="account-menu" aria-label={say("shell.account")} className="ml-1 flex size-8 items-center justify-center rounded-full bg-primary text-xs font-semibold text-on-primary uppercase shadow-primary transition-colors hover:bg-primary-hover">{(me.data.name || me.data.email).slice(0, 1)}</button>} />
          </div>
        </div>
        {phone && nav && <div className="border-t border-line px-1.5 py-1">{nav}</div>}
      </header>
      <div className={cx("flex min-w-0 flex-1", full && "min-h-0")}>
        {!phone && (
          <nav aria-label={repoId ? say("shell.repository") : say("shell.main")} data-testid="rail" className="sticky top-12 z-20 flex h-[calc(100dvh-3rem)] w-[4.75rem] shrink-0 flex-col items-center gap-1 overflow-y-auto border-r border-line bg-canvas py-2 [scrollbar-width:none]">
            {rail("/app/", word("Projects"), PAGE_ICON.home, home, "nav-projects")}
            {inProject && (project?.repositories.length !== 1 || !repoId) && rail(`/app/project/?project=${inProject}`, word("Project"), PAGE_ICON.project, path.startsWith("/app/project"), "nav-project")}
            {repoId && TABS.map(([page, label, id]) => rail(repoHref(page, repoId), label, PAGE_ICON[page], path.startsWith(`/app/${page}`) || (page === "repo" && path.startsWith("/app/compare")), id))}
            <span className="flex-1" />
            {rail("/app/settings/", word("Settings"), Settings, path.startsWith("/app/settings"), "nav-settings")}
          </nav>
        )}
        <main id="main" className={cx("flex min-w-0 flex-1 flex-col", full ? "min-h-0" : "bg-bg")}>{children}</main>
      </div>
      <Palette />
      <SymbolMenu />
    </div>
  );
}

/** Width and heading shared by the ordinary pages. */
export function Page({ title, about, actions, children, narrow, wide }: { title: ReactNode; about?: ReactNode; actions?: ReactNode; children: ReactNode; narrow?: boolean; /** Uses the room of a large screen. */ wide?: boolean }) {
  return (
    <div className={cx("mx-auto w-full px-4 pt-10 pb-24 sm:px-6", narrow ? "max-w-3xl" : wide ? "max-w-6xl min-[1600px]:max-w-[108rem] min-[1600px]:px-10" : "max-w-6xl")}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0"><h1 className="text-[2rem] leading-[1.15] font-bold tracking-[-0.02em]">{title}</h1>{about && <div className="mt-1.5 max-w-prose text-[0.9375rem] text-pretty text-muted">{about}</div>}</div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="mt-8">{children}</div>
    </div>
  );
}

/** A part of the narrow column beside the main one. All of them share one sheet. */
export function Fact({ title, children, testid }: { title: string; children: ReactNode; testid?: string }) {
  return <section data-testid={testid} className="border-t border-line px-5 py-4.5 first:border-0"><h2 className="mb-2.5 text-[0.8125rem] font-semibold">{title}</h2>{children}</section>;
}

export function Section({ title, aside, children, testid, id }: { title: string; aside?: ReactNode; children: ReactNode; testid?: string; id?: string }) {
  return (
    <section data-testid={testid} id={id} className="mb-11 scroll-mt-28 last:mb-0">
      <div className="mb-3 flex items-baseline justify-between gap-4"><h2 className="font-display text-[1.1875rem] font-semibold">{title}</h2>{aside && <div className="text-xs text-muted">{aside}</div>}</div>
      {children}
    </section>
  );
}

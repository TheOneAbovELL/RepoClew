import { say } from "@/lib/say";
import Link from "next/link";
import type { ReactNode } from "react";
import { ThemeToggle } from "@/components/app/theme-toggle";
import { ButtonLink } from "@/components/ui/basic";
import { Logo } from "@/components/ui/logo";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-8 px-4 sm:px-6">
        <Link href="/" className="rounded-sm"><Logo className="text-xl" /></Link>
        <nav aria-label={say("site.main")} className="hidden gap-1 text-[0.875rem] text-muted md:flex">{[["/#features", "Features"], ["/#languages", "Languages"], ["/#privacy", "Privacy"], ["/#pricing", "Pricing"]].map(([href, t]) => <Link key={href} href={href!} className="rounded-md px-2.5 py-1.5 transition-colors hover:bg-hover hover:text-text">{t}</Link>)}</nav>
        <div className="ml-auto flex items-center gap-1.5"><ThemeToggle /><ButtonLink href="/login/" variant="ghost" data-testid="landing-cta-login">{say("site.sign-in")}</ButtonLink><ButtonLink href="/register/" variant="primary" className="max-sm:hidden">{say("site.create-an-account")}</ButtonLink></div>
      </div>
    </header>
  );
}
export function SiteFooter() {
  return (
    <footer className="border-t border-line"><div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-3 px-4 py-10 text-[0.8125rem] text-muted sm:px-6"><Logo className="text-base text-text" /><span>{say("site.reads-code-never-runs-it")}</span><nav aria-label={say("site.footer")} className="flex gap-5 sm:ml-auto"><Link className="hover:text-text" href="/privacy/">{say("site.privacy")}</Link><Link className="hover:text-text" href="/terms/">{say("site.terms")}</Link><Link className="hover:text-text" href="/login/">{say("site.sign-in")}</Link></nav></div></footer>
  );
}
export function TextPage({ title, children }: { title: string; children: ReactNode }) {
  return <><SiteHeader /><main className="mx-auto max-w-2xl px-4 py-16 sm:px-6"><h1 className="mb-8 text-[2.5rem] leading-tight font-bold tracking-[-0.022em]">{title}</h1><div className="prose-doc">{children}</div></main><SiteFooter /></>;
}

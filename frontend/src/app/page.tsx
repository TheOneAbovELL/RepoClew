import type { ReactNode } from "react";
import { LanguageTable } from "@/components/landing/languages";
import { LandingPreview, SampleAnswer } from "@/components/landing/preview";
import { SiteFooter, SiteHeader } from "@/components/landing/site";
import { ButtonLink } from "@/components/ui/basic";
import { Inline } from "@/components/ui/code";
import { preview } from "@/lib/preview";
import type { Certainty } from "@/lib/types";

const Line = ({ c }: { c: Certainty }) => <svg width="20" height="6" className="shrink-0 text-muted" role="img" aria-label={c}><line x2="20" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={c === "inferred" ? "4 3" : undefined} /></svg>;

const H2 = "font-display text-[2.25rem] leading-tight font-bold tracking-[-0.022em]";

/** A claim in the margin, and the engine's own output beside it. */
function Feature({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return <section className="grid grid-cols-1 gap-x-14 gap-y-6 py-7 lg:grid-cols-[19rem_minmax(0,1fr)]"><div className="lg:pt-6"><h3 className="font-display text-[1.375rem] leading-snug font-semibold">{title}</h3><p className="mt-2.5 text-[0.9375rem] leading-relaxed text-muted">{text}</p></div><div className="sheet min-w-0 p-5 sm:p-7">{children}</div></section>;
}

export default function Landing() {
  const { steps, impact, ask } = preview, reserve = preview.files[0]!.passages.find((p) => p.name === "reserve_stock")!;
  const loop = (["beginner", "intermediate", "deep"] as const).map((l) => [l, reserve.levels[l].lines.find((x) => x.start === 15)?.text ?? ""] as const);
  return (
    <>
      <SiteHeader />
      <main>
        <div data-theme="dark" className="stage text-text"><div className="mx-auto max-w-6xl px-4 pt-16 pb-20 sm:px-6 sm:pt-24 lg:pb-28">
          <div className="grid grid-cols-1 items-end gap-x-14 gap-y-7 lg:grid-cols-[minmax(0,1fr)_23rem]">
          <h1 className="text-[2.75rem] leading-[1.04] font-bold tracking-[-0.025em] sm:text-6xl lg:text-[4rem]">Understand the system. <span className="block">Not just the code.</span></h1>
          <div><p className="text-[1.0625rem] leading-relaxed text-muted">RepoClew reads your repositories, works out how their parts are connected, and teaches you the result: from the first question of a beginner to the reach of a change. Statements point to their line in the code, and say when they are only likely.</p>
          <div className="mt-6 flex flex-wrap gap-3"><ButtonLink href="/register/" size="lg" variant="primary" data-testid="landing-cta-register">Create an account</ButtonLink><ButtonLink href="#features" size="lg">See how it works</ButtonLink></div></div>
          </div>
          <div className="mt-14 sm:mt-18"><LandingPreview /></div>
        </div></div>

        <div id="features" className="mx-auto max-w-6xl px-4 pt-24 pb-20 sm:px-6">
          <h2 className={H2}>What it shows you</h2>
          <p className="mt-3 mb-8 max-w-prose text-[0.9375rem] text-muted">The examples are output of the engine on the same sample project.</p>
          <Feature title="The same line, for different readers" text="Five levels, one place in the code. Someone new to programming reads what it is for, an expert reads what must stay true when it changes.">
            <pre className="mb-5 overflow-x-auto rounded-lg bg-marker-wash px-4 py-3 text-[0.8125rem] shadow-[inset_2px_0_0_var(--marker-text)]" tabIndex={0}>{preview.files[0]!.content.split("\n")[14]!.trim()}</pre>
            <dl className="grid gap-4">{loop.map(([l, t]) => <div key={l} className="grid grid-cols-1 gap-x-6 sm:grid-cols-[6rem_1fr]"><dt className="text-xs leading-6 text-muted">{{ beginner: "New to code", intermediate: "Programmer", deep: "Expert" }[l]}</dt><dd><Inline text={t} /></dd></div>)}</dl>
          </Feature>
          <Feature title="One click, followed to the database" text="Follow an operation from the button to the stored record, across languages. A solid line was resolved in the source. A dashed one is a likely match, and says so.">
            <ol>{steps.map((s, i) => <li key={i} className="flex items-baseline gap-2.5 py-1" style={{ paddingLeft: `calc(${s.depth} * clamp(0.5rem, 2vw, 1.25rem))` }}>{i > 0 && <span className="self-center"><Line c={s.certainty} /></span>}<span className="min-w-0"><code className="text-[0.8125rem] break-all">{s.name}</code> <span className="text-xs text-faint">{s.endpoint ?? s.stage}</span></span></li>)}</ol>
          </Feature>
          <Feature title="What a change can reach" text="Before you edit a function, see what calls it, near and far, which endpoints rest on it and which tests would notice.">
            <p className="mb-3">If you change <code className="ic">{impact.name}</code></p>
            <ul className="divide-y divide-line border-t border-line">{impact.reached.map((a) => <li key={a.name} className="grid grid-cols-[1fr_auto] items-center gap-3 py-2 sm:grid-cols-[17rem_1fr_auto]"><code className="truncate text-[0.8125rem]" title={a.name}>{a.name}</code><span className="truncate text-xs text-faint max-sm:order-last max-sm:col-span-2">{a.path}{a.test && ", test"}</span><span className="flex items-center gap-2 text-xs text-muted">{a.depth === 1 ? "direct" : `${a.depth} steps`}<Line c={a.certainty} /></span></li>)}</ul>
          </Feature>
          <Feature title="Questions, answered with sources" text="Ask about the repository. Each reference opens the lines it stands for. Without an AI provider, questions about purpose, usage, flow, endpoints and data are answered from the index.">
            <p className="border-l-2 border-line-strong pl-3 font-medium"><Inline text={ask.question} /></p>
            <SampleAnswer />
            <p className="mt-4 text-xs text-faint">Written by {ask.engine}</p>
          </Feature>
          <Feature title="Lessons and documents from your own code" text="Not a course about code in general."><ul className="grid gap-3">{[["Lessons", "A path that starts with the whole and goes folder by folder, with questions answered by the code."], ["Documents", "Overview, onboarding, architecture, API, data and execution flows as Markdown. Each names the version it describes."], ["Diagrams", "System, folders, calls, API and data, with the code one step away."], ["Notes", "Your own remarks, attached to lines."]].map(([t, x]) => <li key={t} className="grid grid-cols-1 gap-x-6 sm:grid-cols-[6rem_1fr]"><span className="font-medium">{t}</span><span className="text-muted">{x}</span></li>)}</ul></Feature>
        </div>

        <section className="border-y border-line bg-bg"><div className="mx-auto max-w-6xl px-4 py-20 sm:px-6"><h2 className={H2}>From source to understanding</h2><ol className="mt-10 grid grid-cols-1 gap-9 md:grid-cols-3 md:gap-6">{[["Import", "A folder, a ZIP file or a GitHub repository. Dependencies, build output and files that usually hold secrets are left out."], ["Index", "The code is parsed and linked. Files that did not change are not parsed again when you update."], ["Read", "Open the code and select code. Explanation, connections, execution and questions all follow the selection."]].map(([t, x], i) => <li key={t}><p className="flex items-center gap-3 font-display text-[1.1875rem] font-semibold"><span className="flex size-8 shrink-0 items-center justify-center rounded-full border-2 border-thread font-sans text-[0.8125rem] font-semibold tabular-nums">{i + 1}</span>{t}{i < 2 && <span aria-hidden className="h-0.5 flex-1 rounded-full bg-thread/55 max-md:hidden" />}</p><p className="mt-3 text-[0.9375rem] leading-relaxed text-muted md:pr-4">{x}</p></li>)}</ol></div></section>

        <section id="languages" className="mx-auto max-w-6xl px-4 py-20 sm:px-6"><h2 className={H2}>Languages, with their limits</h2><p className="mt-3 mb-8 max-w-prose text-[0.9375rem] text-muted">This table is the engine&apos;s own capability list. No type checker is run and no code is executed, so calls that are decided while a program runs can be missed or marked as inferred.</p><LanguageTable /></section>

        <section id="privacy" className="border-y border-line bg-bg"><div className="mx-auto grid grid-cols-1 max-w-6xl gap-x-14 gap-y-10 px-4 py-20 sm:px-6 lg:grid-cols-[19rem_1fr]"><h2 className={H2}>Your code stays where you put it</h2><dl className="grid grid-cols-1 gap-x-12 gap-y-9 sm:grid-cols-2">{[["It is never run", "Repositories are read as text, in memory. Nothing from them is installed or executed."], ["It stays on the server you chose", "RepoClew is self-hosted. Source is stored on that server and only your account can open it."], ["AI is off until you allow it", "Explanations work without a model. If the operator sets up an AI provider, each repository has its own switch, and it says what is sent and where."], ["Deleting means deleting", "Removing a repository removes its source, versions, conversations, notes and documents."]].map(([t, x]) => <div key={t}><dt className="font-display text-[1.125rem] font-semibold">{t}</dt><dd className="mt-2 text-[0.9375rem] leading-relaxed text-muted">{x}</dd></div>)}</dl></div></section>

        <section id="pricing" className="mx-auto max-w-6xl px-4 py-24 sm:px-6"><h2 className={H2}>Pricing</h2><p className="mt-3 max-w-prose text-[1.0625rem] leading-relaxed text-muted">There is no paid plan yet. You run RepoClew on your own machine or server and use all of it. If you connect an AI provider, that provider bills you directly.</p><div className="mt-7 flex flex-wrap gap-3"><ButtonLink href="/register/" size="lg" variant="primary">Create an account</ButtonLink><ButtonLink href="/login/" size="lg">Sign in</ButtonLink></div></section>
      </main>
      <SiteFooter />
    </>
  );
}

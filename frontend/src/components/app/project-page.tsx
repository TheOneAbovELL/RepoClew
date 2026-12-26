"use client";
import { rich, say } from "@/lib/say";
import { useQuery } from "@tanstack/react-query";
import { GraduationCap, Plus, Users, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Button, ButtonLink, Empty, ErrorState, IconButton, pill, SearchInput, Skeleton, SkeletonText } from "@/components/ui/basic";
import { FileGlyph, SymbolIcon } from "@/components/ui/glyph";
import { Graph, type GEdge, type GNode } from "@/components/graph/graph";
import { LessonPanel } from "@/components/learn/architecture-lesson";
import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { num, plural, where } from "@/lib/format";
import { useDebounced, useMedia, usePrefs, useProjects } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { LINK_LEVEL, LINK_WORD } from "@/lib/across";
import type { ArchitectureLesson, Chapter, Connections, CrossLink, CrossSearch, Spot } from "@/lib/types";
import Link from "next/link";
import { People } from "./members";
import { Page } from "./shell";

const FOUND: Record<string, string> = { symbol: say("project-page.functions-and-types"), endpoint: "Addresses", data: say("project-page.stored-data"), event: say("project-page.events-and-queues"), package: "Packages", setting: "Settings", file: "Files", text: say("project-page.in-the-text") };
const GRAPH: Record<string, string> = { api: "requests", package: "imports", event: "publishes", data: "queries", type: "references", config: "configures", service: "configures" };
const WORDS: Record<string, [string, string]> = { api: ["request", "requests"], package: ["package link", "package links"], event: ["event", "events"], data: ["shared table", "shared tables"], type: ["shared type", "shared types"], config: ["setting", "settings"], service: ["service link", "service links"] };
const ROLE: Record<string, [string, string]> = { interface: ["Interface", "Interface"], service: ["Service", "Logic"], library: ["Library", "Shared"], infrastructure: ["Infrastructure", "Infrastructure"], other: ["", ""] };

export function ProjectPage() {
  const params = useSearchParams(), id = params.get("project") ?? "", projects = useProjects(), project = projects.data?.find((p) => p.id === id);
  const [turn, setTurn] = useState(Number(params.get("learn")) || 0), learn = (n: number) => { setTurn(n); window.history.replaceState(null, "", `/app/project/?project=${id}${n ? `&learn=${n}` : ""}`); };
  const [people, setPeople] = useState(false);
  const [typed, setTyped] = useState(params.get("q") ?? ""), q = useDebounced(typed.trim(), 220);
  const links = useQuery({ queryKey: ["project", id, "connections"], queryFn: ({ signal }) => api.get<Connections>(`/projects/${id}/connections`, undefined, signal), enabled: !!id, staleTime: 20_000 });
  if (projects.isError) return <Page title={say("project-page.project")}><ErrorState error={projects.error} onRetry={() => void projects.refetch()} /></Page>;
  if (!projects.data) return <Page title={say("project-page.project")}><SkeletonText lines={6} /></Page>;
  if (!project) return <Page title={say("project-page.project")}><Empty title={say("project-page.this-project-does-not-exist")} action={<ButtonLink href="/app/">{say("project-page.all-projects")}</ButtonLink>}>{say("project-page.it-may-have-been-deleted-or")}</Empty></Page>;
  if (turn && links.data) return <Lesson project={project.id} name={project.name} d={links.data} turn={turn} go={learn} />;
  const several = (links.data?.repositories.filter((r) => r.ready).length ?? 0) > 1;
  const find = (v: string) => { setTyped(v); window.history.replaceState(null, "", `/app/project/?project=${id}${v.trim() ? `&q=${encodeURIComponent(v.trim())}` : ""}`); };
  return (
    <Page wide title={project.name} about={project.description || say("project-page.read-as-one-system", plural(project.repositories.length, "repository", "repositories"))} actions={<><Button data-testid="project-people" onClick={() => setPeople(true)}><Users className="size-4" />{say("project-page.people")}</Button>{several && <Button variant="primary" data-testid="project-learn" onClick={() => learn(1)}><GraduationCap className="size-4" />{say("project-page.learn-how-it-works-together")}</Button>}{project.role !== "reader" && <ButtonLink href={`/app/import/?project=${id}`}><Plus className="size-4" />{say("project-page.add-a-repository")}</ButtonLink>}</>}>
      <People project={project} open={people} onClose={() => setPeople(false)} />
      {project.role !== "owner" && <p className="-mt-3 mb-5 text-[0.8125rem] text-muted">{rich("project-page.shares-this-project-with-you-you", project.owner, project.role === "editor" ? say("project-page.an-editor") : say("project-page.a-reader"))}</p>}
      <SearchInput value={typed} onChange={(e) => find(e.target.value)} data-testid="project-search" aria-label={say("project-page.search-all-repositories-of-this-project")} placeholder={say("project-page.search-functions-addresses-stored-data-events")} />
      <div className="mt-8">{q.length > 1 ? <Results project={id} q={q} /> : links.isError ? <ErrorState error={links.error} onRetry={() => void links.refetch()} /> : !links.data ? <Skeleton className="h-96 w-full" /> : <System d={links.data} project={id} />}</div>
    </Page>
  );
}

const Level = ({ level }: { level: CrossLink["level"] }) => <span title={LINK_LEVEL[level][1]} className="inline-flex shrink-0 items-center gap-1.5 text-2xs text-faint"><svg width="18" height="6" aria-hidden><line x2="18" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={level === "verified" ? undefined : level === "strong" ? "5 3" : "1.5 3"} /></svg>{LINK_LEVEL[level][0]}</span>;

/** The repositories as boxes and what connects them as lines, one line for each kind between two boxes. A line leads to what is relied on; with `travel`, an event leads to the one who gets it. */
// On a phone the repositories stand above each other in narrower boxes, so that their names can be read.
const PHONE = "(max-width: 639px)", NARROW = 190;

function draw(d: Connections, line: (l: CrossLink) => boolean, box: (id: string) => boolean = () => true, travel = false, width = 232) {
  const nodes: GNode[] = d.repositories.filter((r) => box(r.id)).map((r) => ({ id: r.id, width, height: 74, label: `${r.name}, ${ROLE[r.role]?.[0] ?? ""}`, layer: ROLE[r.role]?.[1] ?? "", quiet: !r.ready, body: <div className="flex h-full flex-col justify-center px-3.5"><p className="truncate text-[0.875rem] font-semibold">{r.name}</p><p className="truncate text-2xs text-muted">{r.ready ? [ROLE[r.role]?.[0], r.languages.slice(0, 2).join(", ")].filter(Boolean).join(", ") : say("project-page.not-read-yet")}</p><p className="truncate text-2xs text-faint">{[r.endpoints && plural(r.endpoints, "address", "addresses"), plural(r.files, "file")].filter(Boolean).join(", ")}</p></div> }));
  const sum = new Map<string, GEdge & { n: number; what: string }>();
  for (const l of d.links) if (line(l) && box(l.from) && box(l.to)) {
    const [a, b] = travel && l.kind === "event" ? [l.to, l.from] : [l.from, l.to], key = `${a}\n${b}\n${l.kind}`, e = sum.get(key);
    if (e) { e.n += 1; if (l.level === "verified") e.certainty = "verified"; } else sum.set(key, { source: a, target: b, kind: GRAPH[l.kind] ?? "references", n: 1, what: l.kind, certainty: l.level === "verified" ? "verified" : "inferred" });
  }
  return { nodes, edges: [...sum.values()].map((e) => ({ ...e, count: e.n, label: `${e.n} ${e.n === 1 ? WORDS[e.what]?.[0] : WORDS[e.what]?.[1]}` })) };
}

/** A lesson about all repositories together, beside a drawing that shows what the chapter speaks about. */
function Lesson({ project, name, d, turn, go }: { project: string; name: string; d: Connections; turn: number; go: (n: number) => void }) {
  const level = usePrefs((s) => s.level), [looked, setLooked] = useState<string[] | null>(null), phone = useMedia(PHONE);
  const q = useQuery({ queryKey: ["project", project, "lesson", level], queryFn: ({ signal }) => api.get<ArchitectureLesson>(`/projects/${project}/lesson`, { level }, signal), placeholderData: (x) => x, staleTime: 20_000 });
  const chapters = q.data?.chapters ?? [], at = Math.min(turn, Math.max(1, chapters.length)) - 1, c: Chapter | undefined = chapters[at];
  const { nodes, edges } = useMemo(() => {
    const seen = looked && looked.length > 1 ? new Set(looked) : c && c.key !== "purpose" && c.focus.length > 1 ? new Set(c.focus) : null;
    const way = c?.key === "request" ? new Set(c.journey.map((j) => `${j.from}\n${j.to}`)) : null;
    // The way of a request shows only the lines that it takes.
    return draw(d, (l) => !way || ["api", "event", "package"].includes(l.kind) && (way.has(`${l.from}\n${l.to}`) || way.has(`${l.to}\n${l.from}`)), (id) => !seen || seen.has(id), !!way, phone ? NARROW : undefined);
  }, [d, c, looked, phone]);
  const turnTo = (n: number) => { setLooked(null); go(n); };
  return (
    <div className="flex h-[calc(100dvh-3rem)] flex-col gap-2 p-2 max-md:h-auto max-md:p-0 lg:flex-row" data-testid="project-lesson">
      <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden border border-line bg-bg max-lg:min-h-72 md:rounded-xl"><Graph key={`${at}-${looked?.join() ?? ""}`} nodes={nodes} edges={edges} selected={looked?.length === 1 ? looked[0]! : null} onSelect={(id) => setLooked(id ? [id] : null)} label={say("project-page.repositories-of-in-this-chapter", name)} nodeTestid="project-node" down={phone} tight={phone} readable={phone ? 0.72 : undefined} /></div>
      {q.data && !chapters.length ? <Empty title={say("project-page.nothing-to-teach-yet")}>{say("project-page.a-lesson-needs-at-least-two")}</Empty> : <LessonPanel after={`/app/project/?project=${project}`} lesson={q.data} error={q.error} retry={() => void q.refetch()} at={at} chosen={looked?.length === 1 ? looked[0]! : null} look={setLooked} named={(k) => d.repositories.find((r) => r.id === k)?.name} go={(i) => turnTo(i + 1)} close={() => turnTo(0)} />}
    </div>
  );
}

function System({ d, project }: { d: Connections; project: string }) {
  const [chosen, setChosen] = useState<string | null>(null), [kind, setKind] = useState(""), by = useMemo(() => new Map(d.repositories.map((r) => [r.id, r])), [d]);
  const links = d.links.filter((l) => (!kind || l.kind === kind) && (!chosen || l.from === chosen || l.to === chosen)), kinds = Object.entries(d.counts).filter(([, n]) => n);
  const phone = useMedia(PHONE), { nodes, edges } = useMemo(() => draw(d, (l) => !kind || l.kind === kind, undefined, false, phone ? NARROW : undefined), [d, kind, phone]);
  if (!d.repositories.length) return <Empty title={say("project-page.no-repositories-yet")} action={<ButtonLink variant="primary" href={`/app/import/?project=${project}`}>{say("project-page.add-a-repository")}</ButtonLink>}>{say("project-page.put-the-repositories-of-one-system")}</Empty>;
  const pairs = new Map<string, CrossLink[]>(); for (const l of links) pairs.set(`${l.from}\n${l.to}`, [...(pairs.get(`${l.from}\n${l.to}`) ?? []), l]);
  return (
    // On a large screen the drawing stays in sight while the list beside it is read.
    <div className="xl:grid xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] xl:items-start xl:gap-8 min-[1800px]:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="relative h-[26rem] overflow-hidden rounded-xl border border-line bg-bg xl:sticky xl:top-16 xl:h-[min(34rem,calc(100dvh-9rem))]" data-testid="project-map"><Graph nodes={nodes} edges={edges} selected={chosen} onSelect={setChosen} label={say("project-page.repositories-of-this-project-and-what")} nodeTestid="project-node" snug down={phone} tight={phone} readable={phone ? 0.72 : undefined} /></div>
      <div className="mt-8 grid grid-cols-1 gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1fr)_17rem] xl:mt-0 xl:grid-cols-1 min-[1800px]:grid-cols-[minmax(0,1fr)_17rem]">
        <section data-testid="project-links">
          <div className="mb-3 flex flex-wrap items-center gap-2"><h2 className="mr-2 text-[1.0625rem] font-semibold tracking-[-0.01em]">{chosen ? say("project-page.connections-of", by.get(chosen)?.name) : say("project-page.what-connects-them")}</h2>{chosen && <IconButton label={say("project-page.show-all-connections")} className="size-6" onClick={() => setChosen(null)}><X className="size-3.5" /></IconButton>}{kinds.length > 1 && kinds.map(([k, n]) => <button key={k} type="button" aria-pressed={kind === k} className={pill(kind === k)} onClick={() => setKind(kind === k ? "" : k)}>{LINK_WORD[k] ?? k} {num(n)}</button>)}</div>
          {links.length > 0 && <p className="-mt-1 mb-4 text-[0.8125rem] text-muted">{say("project-page.choose-a-box-to-see-only")}</p>}
          {!links.length && <Empty className="sheet px-5" title={d.repositories.length < 2 ? say("project-page.one-repository-so-far") : say("project-page.no-connection-was-found")}>{d.repositories.length < 2 ? say("project-page.add-the-other-parts-of-the") : say("project-page.nothing-in-the-code-proves-that")}</Empty>}
          {[...pairs].map(([key, list]) => { const [from, to] = key.split("\n") as [string, string]; return (
            <section key={key} className="mb-7"><h3 className="flex items-center gap-2 border-b border-line pb-2 font-medium"><Link className="hover:underline" href={repoHref("repo", from)}>{by.get(from)?.name}</Link><span className="text-xs font-normal text-muted">{say("project-page.relies-on")}</span><Link className="hover:underline" href={repoHref("repo", to)}>{by.get(to)?.name}</Link></h3>
              <ul className="divide-y divide-line">{list.map((l) => <li key={l.id}><details data-testid="project-link" data-level={l.level} className="py-2.5"><summary className="flex! list-none items-baseline gap-3"><span className="w-20 shrink-0 text-xs text-muted">{LINK_WORD[l.kind] ?? l.kind}</span><code className="min-w-0 flex-1 truncate text-[0.8125rem]">{l.title.replace(/\{\}/g, "{…}")}</code><Level level={l.level} /></summary>
                <div className="mt-2.5 grid gap-2.5 pl-23 text-[0.8125rem] max-sm:pl-0"><p className="text-muted">{l.why}</p><End repo={from} name={by.get(from)?.name ?? ""} s={l.source} /><End repo={to} name={by.get(to)?.name ?? ""} s={l.target} /></div></details></li>)}</ul></section>
          ); })}
          {d.truncated && <p className="text-xs text-muted">{say("project-page.there-are-more-connections-than-can")}</p>}
        </section>
        <aside className="grid h-fit gap-7 text-[0.8125rem]">
          <section><h2 className="mb-2 font-semibold">{say("project-page.repositories")}</h2><ul className="grid gap-3">{d.repositories.map((r) => <li key={r.id}><Link href={repoHref("repo", r.id)} className="font-medium hover:underline">{r.name}</Link><p className="line-clamp-3 text-muted">{r.ready ? r.summary : say("project-page.it-has-no-finished-version-yet")}</p></li>)}</ul></section>
          {d.unmatched.length > 0 && <section data-testid="project-unmatched"><h2 className="font-semibold">{say("project-page.without-a-partner")}</h2><p className="mb-2 text-muted">{say("project-page.these-lead-out-of-a-repository")}</p><ul className="grid gap-2.5">{d.unmatched.slice(0, 12).map((u, i) => <li key={i}><Link href={codeHref(u.repository, u.path, u.line)} className="block truncate font-mono text-xs hover:underline">{u.text}</Link><span className="text-xs text-faint">{by.get(u.repository)?.name}, {where(u.path, u.line)}</span></li>)}</ul>{d.unmatched.length > 12 && <p className="mt-2 text-xs text-faint">{rich("project-page.more", num(d.unmatched.length - 12))}</p>}</section>}
          {d.limits.map((x) => <p key={x} className="text-xs text-faint">{x}</p>)}
        </aside>
      </div>
    </div>
  );
}

const End = ({ repo, name, s }: { repo: string; name: string; s: Spot }) => <Link href={codeHref(repo, s.path, s.line)} className="block min-w-0 rounded-md border border-line bg-bg px-3 py-2 hover:border-line-strong"><span className="block truncate text-xs text-muted">{name}, {where(s.path, s.line)}</span><code className="block truncate text-xs">{s.text}</code></Link>;

function Results({ project, q }: { project: string; q: string }) {
  const [kind, setKind] = useState(""), r = useQuery({ queryKey: ["project", project, "search", q, kind], queryFn: ({ signal }) => api.get<CrossSearch>(`/projects/${project}/search`, { q, ...(kind ? { kind, limit: 60 } : {}) }, signal), placeholderData: (x) => x, staleTime: 20_000 }), d = r.data;
  if (r.isError) return <ErrorState error={r.error} onRetry={() => void r.refetch()} />;
  if (!d) return <SkeletonText lines={8} />;
  const groups = d.groups.filter((g) => g.items.length);
  return (
    <div data-testid="project-results" aria-busy={r.isPlaceholderData} className={cx(r.isPlaceholderData && "opacity-60")}>
      <p className="mb-5 flex flex-wrap items-center gap-2 text-[0.8125rem] text-muted">{kind ? <button type="button" className="underline underline-offset-3" onClick={() => setKind("")}>{say("project-page.all-kinds")}</button> : <>{rich("project-page.searched", plural(d.searched, "repository", "repositories"))}</>}{d.waiting.length > 0 && say("project-page.not-read-yet-2", d.waiting.join(", "))}</p>
      {!groups.length && <Empty title={say("project-page.nothing-matches", q)}>{say("project-page.try-a-part-of-the-name")}</Empty>}
      {groups.map((g) => <section key={g.kind} className="mb-8"><div className="flex items-baseline justify-between border-b border-line pb-2"><h2 className="font-semibold">{FOUND[g.kind] ?? g.kind}</h2>{g.total > g.items.length && <button type="button" className="text-xs text-muted underline underline-offset-3" onClick={() => setKind(g.kind)}>{rich("project-page.show-more-of", num(g.total))}</button>}</div>
        <ul className="divide-y divide-line">{g.items.map((x, i) => <li key={i} className="group relative flex items-start gap-3 py-2.5 hover:bg-hover/50"><span className="mt-0.5 shrink-0">{x.symbol?.kind ? <SymbolIcon kind={x.symbol.kind} /> : <FileGlyph path={x.path} />}</span><div className="min-w-0 flex-1"><p className="flex items-baseline gap-2"><Link data-testid="project-result" href={codeHref(x.repository.id, x.path, x.line, x.symbol?.end)} className="truncate font-mono text-[0.8125rem] font-medium after:absolute after:inset-0">{x.title}</Link>{x.note && <span className="truncate text-xs text-muted">{x.note}</span>}</p>{x.text && <code className="block truncate text-xs text-muted">{x.text}</code>}<p className="truncate text-xs text-faint">{where(x.path, x.line)}{x.used_by > 0 && say("project-page.used-in", plural(x.used_by, "place"))}{x.across > 0 && say("project-page.connected-to-in-other-repositories", plural(x.across, "place"))}</p></div><span className="shrink-0 rounded-sm bg-hover px-1.5 py-0.5 text-2xs text-muted">{x.repository.name}</span></li>)}</ul></section>)}
      {d.limits.map((x) => <p key={x} className="text-xs text-faint">{x}</p>)}
    </div>
  );
}

"use client";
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
import { useDebounced, usePrefs, useProjects } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { LINK_LEVEL, LINK_WORD } from "@/lib/across";
import type { ArchitectureLesson, Chapter, Connections, CrossLink, CrossSearch, Spot } from "@/lib/types";
import Link from "next/link";
import { People } from "./members";
import { Page } from "./shell";

const FOUND: Record<string, string> = { symbol: "Functions and types", endpoint: "Addresses", data: "Stored data", event: "Events and queues", package: "Packages", setting: "Settings", file: "Files", text: "In the text" };
const GRAPH: Record<string, string> = { api: "requests", package: "imports", event: "publishes", data: "queries", type: "references", config: "configures", service: "configures" };
const WORDS: Record<string, [string, string]> = { api: ["request", "requests"], package: ["package link", "package links"], event: ["event", "events"], data: ["shared table", "shared tables"], type: ["shared type", "shared types"], config: ["setting", "settings"], service: ["service link", "service links"] };
const ROLE: Record<string, [string, string]> = { interface: ["Interface", "Interface"], service: ["Service", "Logic"], library: ["Library", "Shared"], infrastructure: ["Infrastructure", "Infrastructure"], other: ["", ""] };

export function ProjectPage() {
  const params = useSearchParams(), id = params.get("project") ?? "", projects = useProjects(), project = projects.data?.find((p) => p.id === id);
  const [turn, setTurn] = useState(Number(params.get("learn")) || 0), learn = (n: number) => { setTurn(n); window.history.replaceState(null, "", `/app/project/?project=${id}${n ? `&learn=${n}` : ""}`); };
  const [people, setPeople] = useState(false);
  const [typed, setTyped] = useState(params.get("q") ?? ""), q = useDebounced(typed.trim(), 220);
  const links = useQuery({ queryKey: ["project", id, "connections"], queryFn: ({ signal }) => api.get<Connections>(`/projects/${id}/connections`, undefined, signal), enabled: !!id, staleTime: 20_000 });
  if (projects.isError) return <Page title="Project"><ErrorState error={projects.error} onRetry={() => void projects.refetch()} /></Page>;
  if (!projects.data) return <Page title="Project"><SkeletonText lines={6} /></Page>;
  if (!project) return <Page title="Project"><Empty title="This project does not exist" action={<ButtonLink href="/app/">All projects</ButtonLink>}>It may have been deleted, or it belongs to another account.</Empty></Page>;
  if (turn && links.data) return <Lesson project={project.id} name={project.name} d={links.data} turn={turn} go={learn} />;
  const several = (links.data?.repositories.filter((r) => r.ready).length ?? 0) > 1;
  const find = (v: string) => { setTyped(v); window.history.replaceState(null, "", `/app/project/?project=${id}${v.trim() ? `&q=${encodeURIComponent(v.trim())}` : ""}`); };
  return (
    <Page title={project.name} about={project.description || `${plural(project.repositories.length, "repository", "repositories")}, read as one system.`} actions={<><Button data-testid="project-people" onClick={() => setPeople(true)}><Users className="size-4" />People</Button>{several && <Button variant="primary" data-testid="project-learn" onClick={() => learn(1)}><GraduationCap className="size-4" />Learn how it works together</Button>}{project.role !== "reader" && <ButtonLink href={`/app/import/?project=${id}`}><Plus className="size-4" />Add a repository</ButtonLink>}</>}>
      <People project={project} open={people} onClose={() => setPeople(false)} />
      {project.role !== "owner" && <p className="-mt-3 mb-5 text-[0.8125rem] text-muted">{project.owner} shares this project with you. You are {project.role === "editor" ? "an editor" : "a reader"}.</p>}
      <SearchInput value={typed} onChange={(e) => find(e.target.value)} data-testid="project-search" aria-label="Search all repositories of this project" placeholder="Search functions, addresses, stored data, events, settings and text in all repositories" />
      <div className="mt-8">{q.length > 1 ? <Results project={id} q={q} /> : links.isError ? <ErrorState error={links.error} onRetry={() => void links.refetch()} /> : !links.data ? <Skeleton className="h-96 w-full" /> : <System d={links.data} project={id} />}</div>
    </Page>
  );
}

const Level = ({ level }: { level: CrossLink["level"] }) => <span title={LINK_LEVEL[level][1]} className="inline-flex shrink-0 items-center gap-1.5 text-2xs text-faint"><svg width="18" height="6" aria-hidden><line x2="18" y1="3" y2="3" stroke="currentColor" strokeWidth="1.5" strokeDasharray={level === "verified" ? undefined : level === "strong" ? "5 3" : "1.5 3"} /></svg>{LINK_LEVEL[level][0]}</span>;

/** The repositories as boxes and what connects them as lines, one line for each kind between two boxes. A line leads to what is relied on; with `travel`, an event leads to the one who gets it. */
function draw(d: Connections, line: (l: CrossLink) => boolean, box: (id: string) => boolean = () => true, travel = false) {
  const nodes: GNode[] = d.repositories.filter((r) => box(r.id)).map((r) => ({ id: r.id, width: 232, height: 74, label: `${r.name}, ${ROLE[r.role]?.[0] ?? ""}`, layer: ROLE[r.role]?.[1] ?? "", quiet: !r.ready, body: <div className="flex h-full flex-col justify-center px-3.5"><p className="truncate text-[0.875rem] font-semibold">{r.name}</p><p className="truncate text-2xs text-muted">{r.ready ? [ROLE[r.role]?.[0], r.languages.slice(0, 2).join(", ")].filter(Boolean).join(", ") : "Not read yet"}</p><p className="truncate text-2xs text-faint">{[r.endpoints && plural(r.endpoints, "address", "addresses"), plural(r.files, "file")].filter(Boolean).join(", ")}</p></div> }));
  const sum = new Map<string, GEdge & { n: number; what: string }>();
  for (const l of d.links) if (line(l) && box(l.from) && box(l.to)) {
    const [a, b] = travel && l.kind === "event" ? [l.to, l.from] : [l.from, l.to], key = `${a}\n${b}\n${l.kind}`, e = sum.get(key);
    if (e) { e.n += 1; if (l.level === "verified") e.certainty = "verified"; } else sum.set(key, { source: a, target: b, kind: GRAPH[l.kind] ?? "references", n: 1, what: l.kind, certainty: l.level === "verified" ? "verified" : "inferred" });
  }
  return { nodes, edges: [...sum.values()].map((e) => ({ ...e, count: e.n, label: `${e.n} ${e.n === 1 ? WORDS[e.what]?.[0] : WORDS[e.what]?.[1]}` })) };
}

/** A lesson about all repositories together, beside a drawing that shows what the chapter speaks about. */
function Lesson({ project, name, d, turn, go }: { project: string; name: string; d: Connections; turn: number; go: (n: number) => void }) {
  const level = usePrefs((s) => s.level), [looked, setLooked] = useState<string[] | null>(null);
  const q = useQuery({ queryKey: ["project", project, "lesson", level], queryFn: ({ signal }) => api.get<ArchitectureLesson>(`/projects/${project}/lesson`, { level }, signal), placeholderData: (x) => x, staleTime: 20_000 });
  const chapters = q.data?.chapters ?? [], at = Math.min(turn, Math.max(1, chapters.length)) - 1, c: Chapter | undefined = chapters[at];
  const { nodes, edges } = useMemo(() => {
    const seen = looked && looked.length > 1 ? new Set(looked) : c && c.key !== "purpose" && c.focus.length > 1 ? new Set(c.focus) : null;
    const way = c?.key === "request" ? new Set(c.journey.map((j) => `${j.from}\n${j.to}`)) : null;
    // The way of a request shows only the lines that it takes.
    return draw(d, (l) => !way || ["api", "event", "package"].includes(l.kind) && (way.has(`${l.from}\n${l.to}`) || way.has(`${l.to}\n${l.from}`)), (id) => !seen || seen.has(id), !!way);
  }, [d, c, looked]);
  const turnTo = (n: number) => { setLooked(null); go(n); };
  return (
    <div className="flex h-[calc(100dvh-3rem)] flex-col gap-2 p-2 max-md:h-auto max-md:p-0 lg:flex-row" data-testid="project-lesson">
      <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden border border-line bg-bg max-lg:min-h-72 md:rounded-xl"><Graph key={`${at}-${looked?.join() ?? ""}`} nodes={nodes} edges={edges} selected={looked?.length === 1 ? looked[0]! : null} onSelect={(id) => setLooked(id ? [id] : null)} label={`Repositories of ${name} in this chapter`} nodeTestid="project-node" /></div>
      {q.data && !chapters.length ? <Empty title="Nothing to teach yet">A lesson needs at least two repositories that have finished indexing.</Empty> : <LessonPanel after={`/app/project/?project=${project}`} lesson={q.data} error={q.error} retry={() => void q.refetch()} at={at} chosen={looked?.length === 1 ? looked[0]! : null} look={setLooked} go={(i) => turnTo(i + 1)} close={() => turnTo(0)} />}
    </div>
  );
}

function System({ d, project }: { d: Connections; project: string }) {
  const [chosen, setChosen] = useState<string | null>(null), [kind, setKind] = useState(""), by = useMemo(() => new Map(d.repositories.map((r) => [r.id, r])), [d]);
  const links = d.links.filter((l) => (!kind || l.kind === kind) && (!chosen || l.from === chosen || l.to === chosen)), kinds = Object.entries(d.counts).filter(([, n]) => n);
  const { nodes, edges } = useMemo(() => draw(d, (l) => !kind || l.kind === kind), [d, kind]);
  if (!d.repositories.length) return <Empty title="No repositories yet" action={<ButtonLink variant="primary" href={`/app/import/?project=${project}`}>Add a repository</ButtonLink>}>Put the repositories of one system into this project. What connects them is then worked out from their code.</Empty>;
  const pairs = new Map<string, CrossLink[]>(); for (const l of links) pairs.set(`${l.from}\n${l.to}`, [...(pairs.get(`${l.from}\n${l.to}`) ?? []), l]);
  return (
    <>
      <div className="relative h-[26rem] overflow-hidden rounded-xl border border-line bg-bg" data-testid="project-map"><Graph nodes={nodes} edges={edges} selected={chosen} onSelect={setChosen} label="Repositories of this project and what connects them" nodeTestid="project-node" /></div>
      <div className="mt-8 grid grid-cols-1 gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <section data-testid="project-links">
          <div className="mb-3 flex flex-wrap items-center gap-2"><h2 className="mr-2 text-[1.0625rem] font-semibold tracking-[-0.01em]">{chosen ? `Connections of ${by.get(chosen)?.name}` : "What connects them"}</h2>{chosen && <IconButton label="Show all connections" className="size-6" onClick={() => setChosen(null)}><X className="size-3.5" /></IconButton>}{kinds.length > 1 && kinds.map(([k, n]) => <button key={k} type="button" aria-pressed={kind === k} className={pill(kind === k)} onClick={() => setKind(kind === k ? "" : k)}>{LINK_WORD[k] ?? k} {num(n)}</button>)}</div>
          {!links.length && <Empty className="sheet px-5" title={d.repositories.length < 2 ? "One repository so far" : "No connection was found"}>{d.repositories.length < 2 ? "Add the other parts of the system, such as its interface, its services or shared packages." : "Nothing in the code proves that these repositories use each other. Names that only look alike are not counted."}</Empty>}
          {[...pairs].map(([key, list]) => { const [from, to] = key.split("\n") as [string, string]; return (
            <section key={key} className="mb-7"><h3 className="flex items-center gap-2 border-b border-line pb-2 font-medium"><Link className="hover:underline" href={repoHref("repo", from)}>{by.get(from)?.name}</Link><span className="text-xs font-normal text-muted">relies on</span><Link className="hover:underline" href={repoHref("repo", to)}>{by.get(to)?.name}</Link></h3>
              <ul className="divide-y divide-line">{list.map((l) => <li key={l.id}><details data-testid="project-link" data-level={l.level} className="py-2.5"><summary className="flex! list-none items-baseline gap-3"><span className="w-20 shrink-0 text-xs text-muted">{LINK_WORD[l.kind] ?? l.kind}</span><code className="min-w-0 flex-1 truncate text-[0.8125rem]">{l.title.replace(/\{\}/g, "{…}")}</code><Level level={l.level} /></summary>
                <div className="mt-2.5 grid gap-2.5 pl-23 text-[0.8125rem] max-sm:pl-0"><p className="text-muted">{l.why}</p><End repo={from} name={by.get(from)?.name ?? ""} s={l.source} /><End repo={to} name={by.get(to)?.name ?? ""} s={l.target} /></div></details></li>)}</ul></section>
          ); })}
          {d.truncated && <p className="text-xs text-muted">There are more connections than can be listed.</p>}
        </section>
        <aside className="grid h-fit gap-7 text-[0.8125rem]">
          <section><h2 className="mb-2 font-semibold">Repositories</h2><ul className="grid gap-3">{d.repositories.map((r) => <li key={r.id}><Link href={repoHref("repo", r.id)} className="font-medium hover:underline">{r.name}</Link><p className="line-clamp-3 text-muted">{r.ready ? r.summary : "It has no finished version yet, so its connections are not known."}</p></li>)}</ul></section>
          {d.unmatched.length > 0 && <section data-testid="project-unmatched"><h2 className="font-semibold">Without a partner</h2><p className="mb-2 text-muted">These lead out of a repository, but nothing in this project answers them.</p><ul className="grid gap-2.5">{d.unmatched.slice(0, 12).map((u, i) => <li key={i}><Link href={codeHref(u.repository, u.path, u.line)} className="block truncate font-mono text-xs hover:underline">{u.text}</Link><span className="text-xs text-faint">{by.get(u.repository)?.name}, {where(u.path, u.line)}</span></li>)}</ul>{d.unmatched.length > 12 && <p className="mt-2 text-xs text-faint">{num(d.unmatched.length - 12)} more</p>}</section>}
          {d.limits.map((x) => <p key={x} className="text-xs text-faint">{x}</p>)}
        </aside>
      </div>
    </>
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
      <p className="mb-5 flex flex-wrap items-center gap-2 text-[0.8125rem] text-muted">{kind ? <button type="button" className="underline underline-offset-3" onClick={() => setKind("")}>All kinds</button> : <>Searched {plural(d.searched, "repository", "repositories")}.</>}{d.waiting.length > 0 && ` Not read yet: ${d.waiting.join(", ")}.`}</p>
      {!groups.length && <Empty title={`Nothing matches “${q}”`}>Try a part of the name, an address such as /orders, or a word from the code.</Empty>}
      {groups.map((g) => <section key={g.kind} className="mb-8"><div className="flex items-baseline justify-between border-b border-line pb-2"><h2 className="font-semibold">{FOUND[g.kind] ?? g.kind}</h2>{g.total > g.items.length && <button type="button" className="text-xs text-muted underline underline-offset-3" onClick={() => setKind(g.kind)}>Show more of {num(g.total)}</button>}</div>
        <ul className="divide-y divide-line">{g.items.map((x, i) => <li key={i} className="group relative flex items-start gap-3 py-2.5 hover:bg-hover/50"><span className="mt-0.5 shrink-0">{x.symbol?.kind ? <SymbolIcon kind={x.symbol.kind} /> : <FileGlyph path={x.path} />}</span><div className="min-w-0 flex-1"><p className="flex items-baseline gap-2"><Link data-testid="project-result" href={codeHref(x.repository.id, x.path, x.line, x.symbol?.end)} className="truncate font-mono text-[0.8125rem] font-medium after:absolute after:inset-0">{x.title}</Link>{x.note && <span className="truncate text-xs text-muted">{x.note}</span>}</p>{x.text && <code className="block truncate text-xs text-muted">{x.text}</code>}<p className="truncate text-xs text-faint">{where(x.path, x.line)}{x.used_by > 0 && `, used in ${plural(x.used_by, "place")}`}{x.across > 0 && `, connected to ${plural(x.across, "place")} in other repositories`}</p></div><span className="shrink-0 rounded-sm bg-hover px-1.5 py-0.5 text-2xs text-muted">{x.repository.name}</span></li>)}</ul></section>)}
      {d.limits.map((x) => <p key={x} className="text-xs text-faint">{x}</p>)}
    </div>
  );
}

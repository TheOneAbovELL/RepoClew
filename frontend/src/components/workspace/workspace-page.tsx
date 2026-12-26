"use client";
import { rich, say } from "@/lib/say";
import { ChevronRight, Code2, FolderTree, PanelLeft, ScanText, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Fragment, useEffect, useMemo, useRef } from "react";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import { notAnalysed } from "@/lib/format";
import { IndexProgress } from "@/components/app/index-progress";
import { NoRepo, RepoGone } from "@/components/app/overview-page";
import { useActions, type Action } from "@/components/app/palette";
import { Button, ButtonLink, Empty, ErrorState, IconButton, Skeleton, SkeletonText } from "@/components/ui/basic";
import { copyText, WithContextMenu } from "@/components/ui/overlay";
import { FileGlyph } from "@/components/ui/glyph";
import { symbolProps } from "@/components/ui/symbol-menu";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { useFile, useMedia, useRepo, useRepoId, useStatus, useTree } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { enclosing } from "@/lib/selection";
import { baseName, folderOf } from "@/lib/tree";
import type { FileData, Job, Overview, RepoFull, TreeFile } from "@/lib/types";
import { ask, closeTab, enter, follow, nameStop, openCode, select, showFlow, showLeft, showLinks, showRight, useWork, type Pane, type RightTab } from "@/lib/workspace";
import { ContextPanel } from "./context";
import { Editor } from "./editor";
import { ExplainPanel, useExplanation } from "./explain";
import { DependenciesPanel, FlowPanel } from "./flow";
import { AskPanel, LearnPanel } from "./learn-ask";
import { LeftPanel } from "./left";
import { PlacePanel } from "./place";
import { BackForward, goBack, goForward, ScopeBar, subjectOf, TrailBar, useValues } from "./scope";
import { TraceBar } from "./values";

export function WorkspacePage() {
  const id = useRepoId(), repo = useRepo(id), first = !!repo.data && !repo.data.version;
  const status = useStatus(id, first), job = status.data?.job ?? repo.data?.job ?? null;
  // Files can be read long before everything is linked. The page stays the same one when the rest arrives.
  const early = first && !!status.data?.usable && job?.status !== "failed";
  if (!id) return <NoRepo />;
  if (repo.isError && !repo.data) return <RepoGone error={repo.error} retry={() => void repo.refetch()} />;
  if (!repo.data) return <div className="grid flex-1 grid-cols-[15rem_1fr_22rem] gap-6 p-4 max-md:grid-cols-1"><SkeletonText lines={8} /><SkeletonText lines={10} /><SkeletonText lines={6} /></div>;
  if (first && !early) return <div className="mx-auto w-full max-w-xl px-4 pt-16"><h1 className="mb-6 text-2xl font-semibold tracking-tight">{rich("workspace-page.preparing", repo.data.name)}</h1>{job && <IndexProgress job={job} repo={repo.data} />}</div>;
  return <Loaded key={id} repo={repo.data} early={early ? job : null} />;
}

/** Before anything is ranked, a readme says most, and otherwise the shortest way into the tree. */
function firstToRead(files: readonly TreeFile[] | undefined): string | undefined {
  const list = [...(files ?? [])].sort((a, b) => a.path.split("/").length - b.path.split("/").length || a.path.localeCompare(b.path));
  return (list.find((f) => /^readme\b/i.test(baseName(f.path))) ?? list.find((f) => f.language && f.stored))?.path;
}

const RIGHT: { id: RightTab; label: string; title: string }[] = [
  { id: "explain", label: say("workspace-page.explain"), title: say("workspace-page.what-the-selection-does") }, { id: "context", label: say("workspace-page.repository-context"), title: say("workspace-page.where-it-sits-in-the-repository") }, { id: "flow", label: say("workspace-page.execution-flow"), title: say("workspace-page.what-happens-when-it-runs") },
  { id: "dependencies", label: say("workspace-page.dependencies"), title: say("workspace-page.what-it-uses-and-what-a") }, { id: "learn", label: say("workspace-page.learn"), title: say("workspace-page.ideas-lessons-and-notes") }, { id: "ask", label: say("workspace-page.ask"), title: say("workspace-page.ask-a-question-about-the-code") },
];
const PANES: { id: Pane; label: string; icon: typeof Code2 }[] = [{ id: "files", label: say("workspace-page.files"), icon: FolderTree }, { id: "code", label: say("workspace-page.code"), icon: Code2 }, { id: "explain", label: say("workspace-page.explain"), icon: ScanText }];

function Loaded({ repo, early }: { repo: RepoFull; early: Job | null }) {
  const params = useSearchParams();
  const { path, selection, pane, leftOpen, repo: entered } = useWork(), waiting = !!early;
  const phone = useMedia("(max-width: 767px)"), wide = useMedia("(min-width: 1100px)", true);
  const file = useFile(repo.id, path), x = useExplanation(repo, selection, !waiting && (!phone || pane === "explain"));
  const tree = useTree(repo.id);
  const ov = repo.overview as Overview;

  const want = params.get("path") ?? "", line = Number(params.get("line")) || 0, end = Number(params.get("end")) || line;
  useEffect(() => {
    enter(repo.id);
    if (want) return follow(want, line, end);
    const s = useWork.getState(), first = s.recent[0] ?? ov.entry_points?.[0]?.file ?? ov.key_files?.[0]?.path ?? ov.modules?.[0]?.key_files[0] ?? (waiting ? firstToRead(tree.data?.files) : undefined);
    if (first) window.history.replaceState(null, "", codeHref(repo.id, first));
  }, [repo.id, want, line, end, ov, waiting, tree.data]);
  const question = params.get("ask") ?? "";
  useEffect(() => { if (!question || !want) return; window.history.replaceState(null, "", codeHref(repo.id, want, line || undefined, end || undefined)); showRight("ask"); void ask(question, null); }, [question]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { useWork.setState({ early: waiting }); return () => useWork.setState({ early: false }); }, [waiting]);
  // Names the current stop of the trail after the function it is in.
  const start = selection && !selection.whole && selection.path === file.data?.path ? selection.start : 0;
  const around = file.data && start ? enclosing(file.data.symbols, start).at(-1)?.name : undefined;
  useEffect(() => { if (around) nameStop(around); }, [around, start]);
  useEffect(() => { if (!phone) useWork.setState({ leftOpen: wide }); }, [phone, wide]);

  useValues(repo.id, file.data, !waiting);
  const subject = useMemo(() => (file.data && file.data.path === selection?.path ? subjectOf(file.data.symbols, selection) : null), [file.data, selection]);
  const analysed = !waiting && !!file.data && !notAnalysed(file.data.note), canFollow = useWork((s) => !!s.values?.names.length);
  // The palette offers what fits the open file and the selection, by name.
  const actions: Action[] = useMemo(() => [
    ...(subject ? [{ id: "behaviour", label: say("workspace-page.show-what-does-and-needs", subject.name), run: () => { useWork.setState({ explainView: "behaviour" }); showRight("explain"); } }, { id: "reach", label: say("workspace-page.show-what-a-change-to-would", subject.name), run: () => showLinks("change") }, { id: "uses", label: say("workspace-page.show-where-is-used", subject.name), run: () => showLinks("uses") }] : []),
    ...(canFollow ? [{ id: "values", label: say("workspace-page.follow-a-value"), run: () => showFlow("values") }] : []),
    ...(waiting ? [] : RIGHT).map((t) => ({ id: `tab-${t.id}`, label: t.id === "ask" ? say("workspace-page.ask-a-question-about-the-code") : say("workspace-page.show", t.label.toLowerCase()), run: () => showRight(t.id) })),
    { id: "search", label: say("workspace-page.search-in-the-repository"), keys: "mod+shift+F", run: () => showLeft("search") }, ...(analysed ? [{ id: "outline", label: say("workspace-page.show-the-outline-of-this-file"), run: () => showLeft("outline") }, { id: "whole", label: say("workspace-page.explain-the-whole-file"), run: () => { select(1, 1, true); showRight("explain"); } }] : []),
    { id: "copy", label: say("workspace-page.copy-a-link-to-the-selection"), run: () => void copyText(location.href, say("workspace-page.link-copied")) },
  ], [subject, analysed, canFollow, waiting]);
  useActions(actions);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
      if (mod && e.shiftKey && k === "f") showLeft("search");
      else if (mod && !e.shiftKey && k === "j") showRight("ask");
      else if (e.altKey && !mod && k === "w") closeTab(useWork.getState().path);
      else if (e.altKey && !mod && (k === "arrowleft" || k === "arrowright")) { if (k === "arrowleft") goBack(); else goForward(); }
      else if (e.altKey && !mod && (k === "." || k === ",")) document.querySelector<HTMLElement>(`[data-testid="trace-${k === "." ? "next" : "prev"}"]:not(:disabled)`)?.click();
      else if (e.altKey && !mod && k === "1") { showLeft("files"); requestAnimationFrame(() => document.querySelector<HTMLElement>('[role="treeitem"][tabindex="0"]')?.focus()); }
      else if (e.altKey && !mod && k === "2") { useWork.setState({ pane: "code" }); document.querySelector<HTMLElement>('[data-testid="editor"] textarea, [data-testid="editor"] .native-edit-context')?.focus(); }
      else if (e.altKey && !mod && k === "3") { showRight("explain"); requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-testid="explain-line"]')?.focus()); }
      else return;
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  if (entered !== repo.id) return null;
  const explained = !selection || selection.whole || selection.path !== path ? null : x.data && !x.stale && x.data.path === path ? { start: x.data.start, end: x.data.end } : { start: selection.start, end: selection.end };
  const left = <LeftPanel repo={repo.id} file={file.data} early={waiting} />;
  const center = (
    <div className="flex h-full min-h-0 min-w-0 flex-col">
      <Tabs phone={phone} />
      <Breadcrumbs file={file.data} />
      <TrailBar />
      <TraceBar repo={repo.id} />
      {early && <p role="status" data-testid="early-notice" className="flex shrink-0 items-center gap-2 border-b border-line bg-raised px-4 py-2 text-[0.8125rem]"><span aria-hidden className="size-2 shrink-0 animate-pulse-soft rounded-full bg-marker" /><span><span className="font-medium">{say("workspace-page.you-can-read-and-search-already")}</span> <span className="text-muted">{rich("workspace-page.connections-between-files-are-still-being", early.progress > 0 ? say("workspace-page.now-at", Math.round(early.progress * 100)) : "")}</span></span></p>}
      {file.isError ? <ErrorState className="m-4" title={say("workspace-page.this-file-could-not-be-opened")} error={file.error} onRetry={() => void file.refetch()} /> : path && file.data?.path === path ? (
        <>
          {notAnalysed(file.data.note) ? <p role="status" data-testid="file-not-analysed" className="shrink-0 border-b border-line bg-raised px-4 py-2 text-[0.8125rem]"><span className="font-medium">{file.data.note}.</span> <span className="text-muted">{say("workspace-page.you-can-read-this-file-but")}</span></p>
            : (file.data.has_errors || (!file.data.parsed && file.data.note)) ? <p className="shrink-0 border-b border-line px-4 py-1.5 text-xs text-muted">{file.data.has_errors ? say("workspace-page.the-parser-met-syntax-it-does") : file.data.note}</p> : null}
          <Editor repo={repo.id} file={file.data} explained={explained} />
          {!waiting && <CursorBar file={file.data} phone={phone} />}
        </>
      ) : path ? <div className="grid content-start gap-3 p-6 pl-16" role="status" aria-label={say("workspace-page.loading-the-file")}><Skeleton className="h-3 w-2/3" /><Skeleton className="h-3 w-1/2" /><Skeleton className="h-3 w-3/4" /></div> : <p className="p-6 text-muted">{say("workspace-page.choose-a-file-on-the-left")}</p>}
    </div>
  );
  const right = <RightPanel repo={repo} file={file.data} x={x} visible={!phone || pane === "explain"} phone={phone} early={waiting} />;

  if (phone) return (
    <div data-testid="workspace" data-path={path} className="flex min-h-0 flex-1 flex-col">
      <h1 className="sr-only">{repo.name} workspace</h1>
      <div className="relative min-h-0 flex-1">{([["files", left], ["code", center], ["explain", right]] as const).map(([p, body]) => <div key={p} className={cx("absolute inset-0", pane !== p && "invisible")} inert={pane !== p}>{body}</div>)}</div>
      <nav aria-label={say("workspace-page.workspace-view")} className="grid h-15 shrink-0 grid-cols-3 border-t border-line bg-panel pb-[env(safe-area-inset-bottom)]">
        {PANES.map((p) => <button key={p.id} type="button" data-testid={`pane-switch-${p.id}`} aria-pressed={pane === p.id} onClick={() => useWork.setState({ pane: p.id })} className={cx("flex flex-col items-center justify-center gap-0.5 text-2xs", pane === p.id ? "font-medium text-text shadow-[inset_0_2px_0_var(--accent)] [&_svg]:text-accent" : "text-muted")}><p.icon className="size-4.5" />{p.label}</button>)}
      </nav>
    </div>
  );
  const handle = <PanelResizeHandle className="group relative w-2 outline-none before:absolute before:inset-y-3 before:left-[3px] before:w-0.5 before:rounded-full before:transition-colors data-[resize-handle-state=drag]:before:bg-marker-text data-[resize-handle-state=hover]:before:bg-line-strong focus-visible:before:bg-marker-text" />;
  return (
    <div data-testid="workspace" data-path={path} className="flex min-h-0 flex-1 px-2 pb-2">
      <h1 className="sr-only">{repo.name} workspace</h1>
      <PanelGroup direction="horizontal" autoSaveId={wide ? "rc-panels-wide" : "rc-panels-narrow"}>
        {leftOpen && <><Panel id="left" order={1} className={ISLAND} defaultSize={wide ? 18 : 28} minSize={12} maxSize={40}>{left}</Panel>{handle}</>}
        <Panel id="center" order={2} className={cx(ISLAND, "bg-bg")} defaultSize={wide ? 48 : 40} minSize={25}>{center}</Panel>
        {handle}
        <Panel id="right" order={3} className={ISLAND} defaultSize={wide ? 34 : 45} minSize={22} maxSize={60}>{right}</Panel>
      </PanelGroup>
    </div>
  );
}

/** The three parts lie side by side on the canvas, each with an edge of its own. */
const ISLAND = "rounded-xl border border-line shadow-sheet";

function Tabs({ phone }: { phone: boolean }) {
  const { tabs, path, leftOpen } = useWork();
  const names = tabs.map(baseName);
  useEffect(() => { document.querySelector(`[data-testid="editor-tab"][data-active="true"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [path, tabs.length]);
  return (
    <div className="flex h-11 shrink-0 items-stretch border-b border-line bg-panel">
      {!phone && <span className="flex items-center border-r border-line px-1.5"><IconButton label={leftOpen ? say("workspace-page.hide-the-file-panel") : say("workspace-page.show-the-file-panel")} active={leftOpen} onClick={() => useWork.setState({ leftOpen: !leftOpen })}><PanelLeft className="size-4" /></IconButton></span>}
      <div role="tablist" aria-label={say("workspace-page.open-files")} onKeyDown={arrows()} className="flex min-w-0 flex-1 overflow-x-auto [scrollbar-width:none]">
        {tabs.map((t) => (
          <WithContextMenu key={t} items={[{ label: say("workspace-page.close"), keys: "alt+W", onSelect: () => closeTab(t) }, { label: say("workspace-page.close-others"), disabled: tabs.length < 2, onSelect: () => { tabs.filter((o) => o !== t).forEach((o) => { if (o !== path) closeTab(o); }); if (t !== path) { openCode(t); closeTab(path); } } }, "line", { label: say("workspace-page.copy-path"), onSelect: () => void copyText(t, say("workspace-page.path-copied")) }]}>
            <div data-testid="editor-tab" data-path={t} data-active={t === path} className={cx("group flex shrink-0 items-center border-r border-line text-[0.8125rem]", t === path ? "bg-bg font-medium shadow-[inset_0_2px_0_var(--marker),0_1px_0_var(--bg)]" : "text-muted hover:bg-hover/50 hover:text-text")} onAuxClick={(e) => e.button === 1 && closeTab(t)}>
              <button type="button" role="tab" aria-selected={t === path} tabIndex={t === path ? 0 : -1} title={t} onClick={() => openCode(t)} onKeyDown={(e) => { if (e.key === "Delete" && tabs.length > 1) closeTab(t); }} className="flex h-full items-center gap-2 pr-1.5 pl-3.5 outline-offset-[-2px]"><FileGlyph path={t} />{baseName(t)}{names.filter((n) => n === baseName(t)).length > 1 && <span className="text-2xs text-faint">{baseName(folderOf(t)) || "top"}</span>}</button>
              {tabs.length > 1 && <button type="button" data-testid="editor-tab-close" tabIndex={-1} aria-hidden title={say("workspace-page.close-delete-or-alt-w")} onClick={() => closeTab(t)} className={cx("mr-1.5 rounded-sm p-0.5 hover:bg-hover focus-visible:opacity-100", t !== path && "opacity-0 group-hover:opacity-100")}><X className="size-3" /></button>}
              {tabs.length === 1 && <span className="w-2" />}
            </div>
          </WithContextMenu>
        ))}
      </div>
    </div>
  );
}

/** One step further out: the folder in the tree, and what it is for beside the code. */
const up = (folder: string) => useWork.setState({ folder, left: "files", leftOpen: true, place: { level: "folder", key: folder }, right: "explain", pane: "explain" });

function Breadcrumbs({ file }: { file: FileData | undefined }) {
  const cursor = useWork((s) => s.cursor), path = useWork((s) => s.path), parts = path.split("/"), around = file?.path === path ? enclosing(file.symbols, cursor) : [];
  return (
    <nav aria-label={say("workspace-page.breadcrumbs")} data-testid="breadcrumbs" className="flex h-8.5 shrink-0 items-center gap-0.5 overflow-x-auto border-b border-line px-2 text-xs whitespace-nowrap text-muted [scrollbar-width:none]">
      <BackForward />
      {parts.map((p, i) => <Fragment key={i}>{i > 0 && <ChevronRight className="size-3 shrink-0 text-faint" aria-hidden />}<button type="button" className="rounded-sm px-1 py-0.5 transition-colors hover:bg-hover hover:text-text" onClick={() => (i === parts.length - 1 ? select(1, file?.lines ?? 1, true) : up(parts.slice(0, i + 1).join("/")))}>{p}</button></Fragment>)}
      {around.map((s) => <Fragment key={s.id}><ChevronRight className="size-3 shrink-0 text-faint" aria-hidden /><button type="button" title={s.signature} {...symbolProps({ ...s, path })} className="rounded-sm px-1 py-0.5 font-medium text-text transition-colors hover:bg-hover" onClick={() => openCode(path, s.start, s.end)}>{s.name}</button></Fragment>)}
    </nav>
  );
}

/** What the cursor is on, and one press to have it explained. The main way in on a phone, where selecting text is awkward. */
function CursorBar({ file, phone }: { file: FileData; phone: boolean }) {
  const cursor = useWork((s) => s.cursor), fn = enclosing(file.symbols, cursor).at(-1), off = notAnalysed(file.note);
  const explain = (start: number, end: number) => { select(start, end); showRight("explain"); };
  if (off && phone) return null;
  return (
    <div className={cx("flex shrink-0 items-center gap-1 border-t border-line bg-panel text-xs text-muted", phone ? "h-12 px-2" : "h-9 px-3.5")}>
      <span className="mr-auto min-w-0 truncate max-sm:hidden">{rich("workspace-page.lines", file.language_name, file.lines)}{file.summary && <span className="text-faint">. {file.summary}</span>}</span>
      {!off && <Button size="sm" variant={phone ? "secondary" : "ghost"} className={phone ? "flex-1" : "px-2"} data-testid="explain-cursor-line" onClick={() => explain(cursor, cursor)}>{rich("workspace-page.explain-line", cursor)}</Button>}
      {fn && <Button size="sm" variant={phone ? "secondary" : "ghost"} className={cx("min-w-0", phone ? "flex-1 shrink" : "px-2")} data-testid="explain-cursor-symbol" onClick={() => explain(fn.start, fn.end)}><span className="truncate">{rich("workspace-page.explain-2", fn.name)}</span></Button>}
    </div>
  );
}

function RightPanel({ repo, file, x, visible, phone, early }: { visible: boolean; phone: boolean; early: boolean; repo: RepoFull; file: FileData | undefined; x: ReturnType<typeof useExplanation> }) {
  const right = useWork((s) => s.right), selection = useWork((s) => s.selection), place = useWork((s) => s.place), strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = strip.current, tab = el?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (el && tab) el.scrollLeft = tab.offsetLeft - (el.clientWidth - tab.offsetWidth) / 2;
  }, [right]);
  return (
    <div className="flex h-full min-h-0 flex-col bg-panel">
      <div ref={strip} role="tablist" aria-label={say("workspace-page.about-the-selection")} className="relative flex h-11 shrink-0 overflow-x-auto border-b border-line px-2 [scrollbar-width:none]"
        onKeyDown={(e) => { const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (!step) return; const i = (RIGHT.findIndex((t) => t.id === right) + step + RIGHT.length) % RIGHT.length; showRight(RIGHT[i]!.id); (e.currentTarget.children[i] as HTMLElement).focus(); }}>
        {RIGHT.map((t) => <button key={t.id} type="button" role="tab" id={`right-${t.id}`} aria-selected={right === t.id} aria-controls="right-body" tabIndex={right === t.id ? 0 : -1} title={t.title} data-testid={`tab-${t.id}`} onClick={() => showRight(t.id)} className={cx("relative shrink-0 px-2 text-xs outline-offset-[-3px] transition-colors", right === t.id ? "font-medium text-text after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:rounded-full after:bg-accent" : "text-muted hover:text-text")}>{t.label}</button>)}
      </div>
      {!early && visible && <ScopeBar file={file} selection={selection} phone={phone} />}
      <div id="right-body" role="tabpanel" aria-labelledby={`right-${right}`} data-scroll className={cx("min-h-0 flex-1", right === "ask" ? "" : "overflow-y-auto")}>
        {/* On a phone the panel is often out of sight, and must not load anything then. */}
        {!visible && right !== "ask" ? null : early ? <Empty className="px-4" title={say("workspace-page.still-being-worked-out")}>{say("workspace-page.explanations-callers-and-execution-flow-need")}</Empty>
          : place && right !== "ask" && right !== "learn" ? <PlacePanel key={`${place.level}:${place.key}`} repo={repo.id} place={place} tab={right} />
          : right === "explain" ? <ExplainPanel repo={repo.id} file={file} selection={selection} x={x} /> : right === "context" ? <ContextPanel repo={repo.id} file={file} selection={selection} /> : right === "flow" ? <FlowPanel repo={repo.id} file={file} selection={selection} />
          : right === "dependencies" ? <DependenciesPanel repo={repo.id} file={file} selection={selection} /> : right === "learn" ? <LearnPanel repo={repo.id} selection={selection} explanation={x.data} /> : <AskPanel repo={repo} selection={place ? null : selection} subject={file && selection && file.path === selection.path ? subjectOf(file.symbols, selection)?.name : undefined} />}
        {right === "flow" && selection && !early && <p className="px-4 pb-4"><ButtonLink size="sm" variant="ghost" className="-ml-2.5" href={repoHref("architecture", repo.id, { view: "flow" })}>{say("workspace-page.open-flows-full-screen")}</ButtonLink></p>}
      </div>
    </div>
  );
}

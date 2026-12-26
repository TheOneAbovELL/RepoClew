"use client";
import { rich, say, word } from "@/lib/say";
import { Command } from "cmdk";
import { FolderGit2, Import, Search, Settings, Zap } from "lucide-react";
import { useRouter } from "next/navigation";
import { Dialog as D } from "radix-ui";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { create } from "zustand";
import { Keys, LEVELS } from "@/components/ui/basic";
import { Dialog, useDialogFocus } from "@/components/ui/overlay";
import { symbolProps } from "@/components/ui/symbol-menu";
import { FileGlyph, PAGE_ICON, SymbolIcon } from "@/components/ui/glyph";
import { useDebounced, usePrefs, useProjects, useRepoData, useRepoId, useTree } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { baseName, filterFiles, folderOf } from "@/lib/tree";
import type { SearchResult, SymbolRef } from "@/lib/types";

export interface Action { id: string; label: string; keys?: string; run: () => void }
export const useCommands = create<{ open: boolean; help: boolean; actions: Action[] }>(() => ({ open: false, help: false, actions: [] }));

/** Adds the actions of the current page to the palette while it is shown. */
export function useActions(actions: Action[]) {
  useEffect(() => {
    useCommands.setState({ actions });
    return () => useCommands.setState({ actions: [] });
  }, [actions]);
}

const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

export function Palette() {
  const { open, help, actions } = useCommands();
  const router = useRouter(), repo = useRepoId();
  const [query, setQuery] = useState("");
  const setOpen = (o: boolean) => { useCommands.setState({ open: o }); setQuery(""); };

  useEffect(() => {
    let chord = 0;
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        e.stopPropagation();
        setQuery("");
        useCommands.setState((s) => ({ open: !s.open }));
        return;
      }
      if (typing(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "?") { e.preventDefault(); useCommands.setState({ help: true }); return; }
      if (e.key === "g") { chord = Date.now(); return; }
      if (Date.now() - chord < 900) {
        const page = { o: "repo", w: "workspace", a: "architecture", l: "learn", d: "docs" }[e.key];
        if (e.key === "h") router.push("/app/");
        else if (page && repo) router.push(repoHref(page, repo));
        chord = 0;
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [router, repo]);

  const focus = useDialogFocus();
  return (
    <>
      <D.Root open={open} onOpenChange={setOpen}>
        <D.Portal>
          <D.Overlay className="fixed inset-0 z-40 animate-fade bg-scrim" />
          <D.Content {...focus} data-testid="palette" aria-describedby={undefined} className="fixed top-[10vh] left-1/2 z-50 w-[calc(100vw-1.5rem)] max-w-2xl -translate-x-1/2 animate-dialog overflow-hidden rounded-xl bg-bg shadow-pop dark:bg-panel">
            <D.Title className="sr-only">{say("palette.command-palette")}</D.Title>
            {open && <Body query={query} setQuery={setQuery} repo={repo} actions={actions} close={() => setOpen(false)} />}
          </D.Content>
        </D.Portal>
      </D.Root>
      <Dialog open={help} onOpenChange={(o) => useCommands.setState({ help: o })} title={say("palette.keyboard-shortcuts")} testid="shortcut-help" wide><Shortcuts /></Dialog>
    </>
  );
}

function Body({ query, setQuery, repo, actions, close }: { query: string; setQuery: (q: string) => void; repo: string; actions: Action[]; close: () => void }) {
  const router = useRouter(), prefs = usePrefs();
  const projects = useProjects(), tree = useTree(repo);
  const q = useDebounced(query.trim(), 150);
  const symbols = useRepoData<SearchResult>(repo, "search", { q, mode: "symbols" }, { enabled: q.length > 1, keep: true });
  const go = (href: string) => () => { close(); router.push(href); };
  const run = (f: () => void) => () => { close(); f(); };
  const project = projects.data?.find((p) => p.repositories.some((r) => r.id === repo))?.id;
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const match = (text: string) => words.every((w) => text.toLowerCase().includes(w));
  const files = useMemo(() => (tree.data && query.trim() ? filterFiles(tree.data.files, query, 8) : []), [tree.data, query]);
  const found = query.trim().length > 1 ? (symbols.data?.symbols ?? []).slice(0, 8) : [];
  const pages: [string, string, ReactNode][] = [
    ...(repo ? ([[word("Overview"), repoHref("repo", repo), <PAGE_ICON.repo key="i" />], [word("Code"), repoHref("workspace", repo), <PAGE_ICON.workspace key="i" />], [word("Architecture"), repoHref("architecture", repo), <PAGE_ICON.architecture key="i" />], [word("Learn"), repoHref("learn", repo), <PAGE_ICON.learn key="i" />], ["Documents", repoHref("docs", repo), <PAGE_ICON.docs key="i" />]] as [string, string, ReactNode][]) : []),
    ...(project ? ([[say("palette.the-whole-project"), `/app/project/?project=${project}`, <PAGE_ICON.project key="i" />]] as [string, string, ReactNode][]) : []), [word("Projects"), "/app/", <PAGE_ICON.home key="i" />], [say("palette.add-a-repository"), "/app/import/", <Import key="i" />], [word("Settings"), "/app/settings/", <Settings key="i" />],
  ];
  const all: Action[] = [
    ...actions,
    ...LEVELS.map((l) => ({ id: `level-${l.id}`, label: say("palette.explain-for", l.hint.split(":")[0]!.toLowerCase()), run: () => prefs.setLevel(l.id) })),
    ...(["dark", "light", "system"] as const).map((t) => ({ id: `theme-${t}`, label: t === "system" ? say("palette.use-the-devices-appearance") : say("palette.use-appearance", t), run: () => prefs.setTheme(t) })),
    { id: "help", label: say("palette.show-keyboard-shortcuts"), keys: "?", run: () => useCommands.setState({ help: true }) },
  ].filter((a) => match(a.label)).slice(0, query ? 8 : 6);
  const repos = (projects.data ?? []).flatMap((p) => p.repositories.map((r) => ({ r, p }))).filter(({ r, p }) => r.id !== repo && r.version && match(`${r.name} ${p.name} repository`)).slice(0, 5);
  return (
    <Command shouldFilter={false} label={say("palette.command-palette")}>
      <div className="relative"><Search aria-hidden className="pointer-events-none absolute top-1/2 left-4.5 size-4 -translate-y-1/2 text-faint" /><Command.Input data-testid="palette-input" value={query} onValueChange={setQuery} placeholder={repo ? say("palette.find-a-file-symbol-page-or") : say("palette.find-a-repository-page-or-action")} className="h-14 w-full border-b border-line bg-transparent pr-4 pl-12 text-[0.9375rem] outline-none placeholder:text-faint" /></div>
      <Command.List className="max-h-[56vh] overflow-y-auto p-2 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-2.5 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-faint">
        <Command.Empty className="px-3 py-8 text-center text-[0.8125rem] text-muted">{q.length > 1 && repo && symbols.isError ? say("palette.the-search-for-names-did-not") : repo && query.trim().length > 1 && (q !== query.trim() || symbols.isFetching) ? say("palette.searching") : <>{rich("palette.nothing-matches", query)}</>}</Command.Empty>
        {files.length > 0 && <Command.Group heading={say("palette.files")}>{files.map((f) => <Row key={f.path} value={say("palette.file", f.path)} icon={<FileGlyph path={f.path} language={f.language} test={f.test} />} onSelect={go(codeHref(repo, f.path))} title={baseName(f.path)} note={folderOf(f.path)} />)}</Command.Group>}
        {found.length > 0 && <Command.Group heading={say("palette.symbols")}>{found.map((s) => <Row key={s.id} symbol={s} value={say("palette.symbol", s.id)} icon={<SymbolIcon kind={s.kind} />} onSelect={go(codeHref(repo, s.path, s.start, s.end))} title={s.name} note={`${s.kind} in ${s.path}`} />)}</Command.Group>}
        {repos.length > 0 && <Command.Group heading={say("palette.repositories")}>{repos.map(({ r, p }) => <Row key={r.id} value={say("palette.repo", r.id)} icon={<FolderGit2 />} onSelect={go(repoHref("repo", r.id))} title={r.name} note={p.name} />)}</Command.Group>}
        {project && query.trim().length > 1 && <Command.Group heading={say("palette.project")}><Row value="everywhere" icon={<PAGE_ICON.project />} onSelect={go(`/app/project/?project=${project}&q=${encodeURIComponent(query.trim())}`)} title={say("palette.search-in-all-repositories", query.trim())} /></Command.Group>}
        {pages.some((p) => match(p[0])) && <Command.Group heading={say("palette.pages")}>{pages.filter((p) => match(p[0])).map(([t, href, icon]) => <Row key={href} value={say("palette.page", t)} icon={icon} onSelect={go(href)} title={t} />)}</Command.Group>}
        {all.length > 0 && <Command.Group heading={say("palette.actions")}>{all.map((a) => <Row key={a.id} value={say("palette.action", a.id)} icon={<Zap />} onSelect={run(a.run)} title={a.label} keys={a.keys} />)}</Command.Group>}
      </Command.List>
      <p aria-hidden className="border-t border-line px-4 py-2 text-xs text-muted max-sm:hidden">{say("palette.arrows-to-move-enter-to")}</p>
    </Command>
  );
}

function Row({ value, icon, title, note, keys, onSelect, symbol }: { symbol?: SymbolRef; value: string; icon: ReactNode; title: string; note?: string; keys?: string; onSelect: () => void }) {
  return (
    <Command.Item value={value} onSelect={onSelect} data-testid="palette-item" {...symbolProps(symbol)} className="flex cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2.25 text-[0.8125rem] data-[selected=true]:bg-hover [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-faint">
      {icon}<span className="max-w-[60%] shrink-0 truncate">{title}</span>{note && <span className="min-w-0 truncate text-xs text-faint">{note}</span>}{keys && <Keys combo={keys} className="ml-auto" />}
    </Command.Item>
  );
}

const SHORTCUTS: [string, [string, string][]][] = [
  ["Everywhere", [["mod+K", say("palette.command-palette")], ["?", say("palette.this-list")], [say("palette.g-then-h"), word("Projects")], [say("palette.g-then-o"), word("Overview")], [say("palette.g-then-w"), "Workspace"], [say("palette.g-then-a"), word("Architecture")], [say("palette.g-then-l"), word("Learn")], [say("palette.g-then-d"), "Documents"]]],
  ["Workspace", [["mod+enter", say("palette.explain-the-selection-or-line")], ["mod+shift+enter", say("palette.widen-to-the-function-around-it")], ["mod+shift+F", say("palette.search-the-repository")], ["mod+J", say("palette.ask-about-the-selection")], ["alt+1", "Files"], ["alt+2", word("Code")], ["alt+3", "Explanation"], ["alt+←", say("palette.back-to-the-previous-place")], ["alt+→", say("palette.forward-again")], ["alt+W", say("palette.close-the-tab")]]],
  [say("palette.in-the-code"), [["F12", say("palette.go-to-definition")], ["alt+F12", say("palette.peek-at-the-definition")], ["shift+F12", say("palette.peek-at-callers-and-references")], ["alt+T", say("palette.follow-the-value-at-the-cursor")], ["alt+shift+T", say("palette.find-where-it-comes-from")], ["alt+.", say("palette.next-step-of-the-value")], ["alt+,", say("palette.step-before")], ["mod+F", say("palette.find-in-this-file")]]],
];
function Shortcuts() {
  return (
    <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
      {SHORTCUTS.map(([title, rows]) => (
        <section key={title}>
          <h3 className="mb-2 text-xs text-muted">{title}</h3>
          <dl className="grid gap-1.5">
            {rows.map(([k, text]) => <div key={k} className="flex items-center justify-between gap-4 text-[0.8125rem]"><dt>{text}</dt><dd>{k.includes(" then ") ? <span className="flex items-center gap-1 text-xs text-faint">{rich("palette.then", <Keys combo="G" />, <Keys combo={k.slice(-1)} />)}</span> : <Keys combo={k} />}</dd></div>)}
          </dl>
        </section>
      ))}
    </div>
  );
}

"use client";
import { rich, say } from "@/lib/say";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ChevronRight, Clock, FolderTree, ListTree, Search, type LucideIcon } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Empty, ErrorState, pill, SearchInput, SkeletonText, Tip } from "@/components/ui/basic";
import { FileGlyph, SymbolIcon } from "@/components/ui/glyph";
import { copyText, WithContextMenu, type MenuEntry } from "@/components/ui/overlay";
import { symbolProps } from "@/components/ui/symbol-menu";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { notAnalysed, plural } from "@/lib/format";
import { useConfig, useDebounced, useRepoData, useTree } from "@/lib/hooks";
import { ancestors, baseName, buildTree, filterFiles, folderOf, visibleRows, type Row } from "@/lib/tree";
import type { FileData, FileSymbol, SearchResult, SymbolRef } from "@/lib/types";
import { openCode, showLeft, showLinks, showRight, useWork, type LeftTab, type RightTab } from "@/lib/workspace";
import { Waiting } from "./shared";

const TABS: { id: LeftTab; label: string; icon: LucideIcon; keys?: string }[] = [
  { id: "files", label: say("left.files"), icon: FolderTree }, { id: "search", label: say("left.search-the-repository"), icon: Search, keys: "mod+shift+F" }, { id: "outline", label: say("left.outline-of-this-file"), icon: ListTree }, { id: "recent", label: say("left.recent-files"), icon: Clock },
];

export function LeftPanel({ repo, file, early }: { repo: string; file: FileData | undefined; early: boolean }) {
  const left = useWork((s) => s.left);
  return (
    <div className="flex h-full min-h-0 flex-col bg-panel">
      <div role="tablist" aria-label={say("left.navigation")} onKeyDown={arrows(false)} className="flex h-11 shrink-0 items-center gap-0.5 border-b border-line px-2">
        {TABS.map((t) => (
          <Tip key={t.id} label={t.label} keys={t.keys}>
            <button type="button" role="tab" aria-selected={left === t.id} tabIndex={left === t.id ? 0 : -1} aria-label={t.label} data-testid={`side-${t.id}`} onClick={() => showLeft(t.id)} className={cx("flex h-7.5 items-center gap-1.5 rounded-md px-2 text-xs transition-colors", left === t.id ? "bg-hover font-medium" : "text-muted hover:bg-hover/60 hover:text-text")}>
              <t.icon className="size-4" />{left === t.id && { files: "Files", search: "Search", outline: "Outline", recent: "Recent" }[t.id]}
            </button>
          </Tip>
        ))}
      </div>
      {left === "files" ? <Files repo={repo} /> : left === "search" ? <RepoSearch key={early ? "early" : "all"} repo={repo} early={early} /> : left === "outline" ? early ? <p className="p-3 text-xs text-muted">{say("left.the-outline-appears-when-the-functions")}</p> : <Outline key={file?.path} file={file} /> : <Recent repo={repo} />}
    </div>
  );
}

function Files({ repo }: { repo: string }) {
  const tree = useTree(repo), path = useWork((s) => s.path), folder = useWork((s) => s.folder);
  const [typed, setQuery] = useState(""), query = useDeferredValue(typed), [open, setOpen] = useState<Set<string>>(new Set()), [focus, setFocus] = useState("");
  const files = tree.data?.files;
  const built = useMemo(() => buildTree(files ?? []), [files]);
  const [seen, setSeen] = useState("");
  const wanted = `${files ? 1 : 0}|${path}|${folder}`;
  if (seen !== wanted) { // Open the folders around the current file, once per change.
    setSeen(wanted);
    const top = files && open.size === 0 ? visibleRows(built, new Set()).filter((r) => r.kind === "dir").map((r) => r.path) : [];
    const next = new Set([...open, ...(files && files.length < 400 ? top : []), ...ancestors(path), ...(folder ? [...ancestors(`${folder}/x`)] : [])]);
    setOpen(next);
    setFocus(folder || path);
  }
  const rows: Row[] = useMemo(() => (query.trim() ? filterFiles(files ?? [], query).map((f) => ({ kind: "file" as const, path: f.path, name: baseName(f.path), depth: 0, open: false, file: f, files: 1 })) : visibleRows(built, open)), [query, files, built, open]);
  const box = useRef<HTMLDivElement>(null);
  // eslint-disable-next-line react-hooks/incompatible-library -- the list is not memoised by the compiler, which is fine here
  const list = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => 28, overscan: 12 });
  const at = rows.findIndex((r) => r.path === focus);
  useEffect(() => { if (at >= 0) list.scrollToIndex(at, { align: "auto" }); }, [at, list]);

  const toggle = (p: string) => setOpen((s) => { const n = new Set(s); if (!n.delete(p)) n.add(p); return n; });
  const act = (r: Row) => { setFocus(r.path); if (r.kind === "dir") toggle(r.path); else openCode(r.path); };
  const onKey = (e: KeyboardEvent) => {
    const r = rows[at], move = (i: number) => { const n = rows[Math.max(0, Math.min(rows.length - 1, i))]; if (n) { setFocus(n.path); requestAnimationFrame(() => box.current?.querySelector<HTMLElement>(`[data-path="${CSS.escape(n.path)}"]`)?.focus()); } };
    if (e.key === "ArrowDown") move(at + 1);
    else if (e.key === "ArrowUp") move(at - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(rows.length - 1);
    else if (e.key === "ArrowRight" && r?.kind === "dir") { if (r.open) move(at + 1); else toggle(r.path); }
    else if (e.key === "ArrowLeft" && r) { if (r.kind === "dir" && r.open) toggle(r.path); else { const up = rows.slice(0, at).findLastIndex((x) => x.depth < r.depth); if (up >= 0) move(up); } }
    else if ((e.key === "Enter" || e.key === " ") && r) act(r);
    else return;
    e.preventDefault();
  };
  // One menu serves the whole tree, for the row that was right-clicked last.
  const [target, setTarget] = useState<Row | null>(null);
  const show = (tab: RightTab) => () => { if (target) { setFocus(target.path); openCode(target.path); showRight(tab); } };
  const copy: MenuEntry = { label: say("left.copy-path"), onSelect: () => void copyText(target?.path ?? "", say("left.path-copied")) };
  const menu: MenuEntry[] = target?.kind === "dir"
    ? [{ label: target.open ? say("left.close-folder") : say("left.open-folder"), onSelect: () => act(target) }, { label: say("left.close-all-folders"), onSelect: () => setOpen(new Set()) }, { label: say("left.what-a-change-here-would-reach"), onSelect: () => { showLinks("change"); useWork.setState({ place: { level: "folder", key: target.path } }); } }, "line", copy]
    : [{ label: say("left.explain-this-file"), onSelect: show("explain") }, { label: say("left.show-what-it-depends-on"), onSelect: show("dependencies") }, { label: say("left.ask-about-it"), onSelect: show("ask") }, "line", copy];
  return (
    <>
      <div className="shrink-0 p-2"><SearchInput aria-label={say("left.filter-files")} placeholder={say("left.filter-files")} data-testid="tree-filter" value={typed} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && rows[0]) act(rows[0]); }} /></div>
      {tree.isError ? <ErrorState className="mx-2" error={tree.error} onRetry={() => void tree.refetch()} /> : !files ? <div className="px-3 py-2"><SkeletonText lines={8} /></div> : rows.length === 0 ? <p className="px-3 text-xs text-muted">{query ? say("left.no-file-matches", query) : say("left.there-are-no-files-in-this")}</p> : (
        <WithContextMenu items={menu}>
        <div ref={box} role="tree" aria-label={say("left.files")} data-testid="tree" onKeyDown={onKey} onContextMenu={(e) => { const row = rows.find((x) => x.path === (e.target as HTMLElement).closest<HTMLElement>("[data-path]")?.dataset.path); if (row) setTarget(row); else e.preventDefault(); }} className="min-h-0 flex-1 overflow-y-auto pb-4">
          <div style={{ height: list.getTotalSize(), position: "relative" }}>
            {list.getVirtualItems().map((v) => {
              const r = rows[v.index]!, here = r.kind === "file" && r.path === path;
              return (
                <div key={r.path} role="treeitem" aria-level={r.depth + 1} aria-expanded={r.kind === "dir" ? r.open : undefined} aria-selected={here} tabIndex={v.index === Math.max(0, at) ? 0 : -1} data-testid="tree-item" data-path={r.path} data-kind={r.kind} title={r.file ? `${r.path}${notAnalysed(r.file.note) ? `\n${r.file.note}` : ""}${r.file.summary ? `\n${r.file.summary}` : ""}` : r.path} onClick={() => act(r)}
                  className={cx("absolute inset-x-1.5 flex h-7 cursor-pointer items-center gap-2 rounded-md pr-2 text-[0.8125rem] outline-offset-[-2px]", here ? "bg-marker-wash font-medium shadow-[inset_2px_0_0_var(--marker-text)]" : "hover:bg-hover")} style={{ transform: `translateY(${v.start}px)`, paddingLeft: 7 + r.depth * 13 }}>
                  {r.file ? <FileGlyph path={r.path} language={r.file.language} test={r.file.test} /> : <ChevronRight className={cx("mx-px size-3.5 shrink-0 text-faint transition-transform duration-150", r.open && "rotate-90")} aria-hidden />}
                  <span className={cx("truncate", r.file && !r.file.stored && "text-faint")}>{r.name}</span>
                  {query && r.file && <span className="min-w-0 truncate text-2xs text-faint">{folderOf(r.path)}</span>}
                  {r.file && r.file.importance >= 0.6 && <span role="img" className="size-1 shrink-0 rounded-full bg-muted" aria-label={say("left.used-by-much-of-the-code")} title={say("left.used-by-much-of-the-code")} />}
                  {r.file && notAnalysed(r.file.note) ? <span className="ml-auto shrink-0 pl-1 text-2xs text-muted" data-testid="tree-not-analysed">{say("left.not-analysed")}</span> : null}
                </div>
              );
            })}
          </div>
        </div>
        </WithContextMenu>
      )}
    </>
  );
}

const MODES = [["all", "Names"], ["text", "Text"], ["symbols", "Symbols"], ["files", "Files"], ["meaning", "Meaning"]] as const;
type Mode = (typeof MODES)[number][0];

/** What can be searched before functions and types are known. */
const EARLY: Mode[] = ["text", "files"];
function RepoSearch({ repo, early }: { repo: string; early: boolean }) {
  const [query, setQuery] = useState(""), [mode, setMode] = useState<Mode>(early ? "text" : "all"), [exact, setExact] = useState(false);
  const config = useConfig(), q = useDebounced(query.trim(), 220), on = q.length > (mode === "text" ? 1 : 0);
  const r = useRepoData<SearchResult>(repo, "search", { q, mode, ...(mode === "text" && exact ? { case: "true" } : {}) }, { enabled: on, keep: true });
  const d = on ? r.data : undefined, none = d && !d.files?.length && !d.symbols?.length && !d.text?.files.length;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="grid shrink-0 gap-2 border-b border-line p-2">
        <SearchInput autoFocus aria-label={say("left.search-the-repository")} data-testid="search-input" placeholder={mode === "meaning" ? say("left.describe-what-you-look-for") : mode === "text" ? say("left.text-in-any-file") : say("left.name-of-a-file-or-symbol")} value={query} onChange={(e) => setQuery(e.target.value)} />
        <div role="radiogroup" aria-label={say("left.search-in")} onKeyDown={arrows()} className="-mx-0.5 flex flex-wrap gap-0.5">{MODES.filter(([id]) => !early || EARLY.includes(id)).map(([id, label]) => <button key={id} type="button" role="radio" aria-checked={mode === id} tabIndex={mode === id ? 0 : -1} data-testid={`search-mode-${id}`} onClick={() => setMode(id)} className={cx(pill(mode === id), "px-2")}>{label}</button>)}</div>
        {mode === "text" && <label className="flex items-center gap-1.5 text-xs text-muted"><input type="checkbox" checked={exact} onChange={(e) => setExact(e.target.checked)} className="accent-(--primary)" />{say("left.match-capital-letters")}</label>}
        {mode === "meaning" && <p className="text-xs text-muted">{config.data?.semantic_search ? say("left.ranked-by-words-names-connections-and") : say("left.ranked-by-words-names-and-connections")}</p>}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto py-2" aria-live="polite" aria-busy={r.isFetching}>
        {!on ? <p className="px-3 text-xs text-muted">{say("left.results-appear-as-you-type")}</p> : r.isError ? <ErrorState className="mx-2" error={r.error} onRetry={() => void r.refetch()} /> : !d ? <div className="px-3"><SkeletonText /></div> : none ? <p className="px-3 text-xs text-muted">{rich("left.nothing-found-for", q)}{mode === "all" && say("left.try-text-to-look-inside-files")}</p> : (
          <>
            {!!d.symbols?.length && <Group title={mode === "all" ? say("left.symbols") : plural(d.symbols.length, "symbol")}>{d.symbols.map((s) => <Hit key={s.id} symbol={s} onClick={() => openCode(s.path, s.start, s.end)} title={s.name} note={`${s.kind} in ${s.path}`} text={s.summary} icon={<SymbolIcon kind={s.kind} />} />)}</Group>}
            {!!d.files?.length && <Group title={say("left.files")}>{d.files.map((f) => <Hit key={f.path} onClick={() => openCode(f.path)} title={baseName(f.path)} note={folderOf(f.path)} text={f.summary} icon={<FileGlyph path={f.path} className="mt-0.5" />} />)}</Group>}
            {d.text?.files.map((f) => (
              <div key={f.path} className="mb-2">
                <p className="sticky top-[-0.5rem] truncate bg-panel px-3 py-1 text-xs font-medium" title={f.path}>{baseName(f.path)} <span className="font-normal text-faint">{folderOf(f.path)}</span></p>
                {f.matches.map((m) => (
                  <button key={m.line} type="button" data-testid="search-result" onClick={() => openCode(f.path, m.line)} className="flex w-full gap-2 px-3 py-0.5 text-left font-mono text-xs hover:bg-hover">
                    <span className="w-7 shrink-0 text-right text-faint">{m.line}</span>
                    <span className="truncate whitespace-pre">{m.text.slice(Math.max(0, m.at - 14), m.at).trimStart()}<mark className="bg-marker-wash text-text">{m.text.slice(m.at, m.at + q.length)}</mark>{m.text.slice(m.at + q.length)}</span>
                  </button>
                ))}
              </div>
            ))}
            {d.text?.truncated && <p className="px-3 text-xs text-muted">{say("left.only-the-first-200-matches-are")}</p>}
          </>
        )}
      </div>
    </div>
  );
}
const Group = ({ title, children }: { title: string; children: ReactNode }) => <section className="mb-3"><h3 className="px-3 pb-1 text-xs text-faint">{title}</h3>{children}</section>;
const Hit = ({ onClick, title, note, text, icon, symbol }: { symbol?: SymbolRef; onClick: () => void; title: string; note: string; text: string; icon: ReactNode }) => (
  <button type="button" data-testid="search-result" {...symbolProps(symbol)} onClick={onClick} className="flex w-full gap-2.5 px-3 py-1.5 text-left hover:bg-hover [&>svg]:mt-0.5 [&>svg]:size-4 [&>svg]:shrink-0">
    {icon}<span className="min-w-0"><span className="block truncate text-[0.8125rem]">{title}</span><span className="block truncate text-2xs text-faint" title={note}>{note}</span>{text && <span className="line-clamp-2 text-xs text-muted">{text}</span>}</span>
  </button>
);

function Outline({ file }: { file: FileData | undefined }) {
  const cursor = useWork((s) => s.cursor), [query, setQuery] = useState(""), box = useRef<HTMLUListElement>(null);
  const { all, depth } = useMemo(() => {
    const symbols = file?.symbols ?? [], byId = new Map(symbols.map((s) => [s.id, s])), depth = new Map<number, number>();
    for (const s of symbols) { let d = 0, p = s.parent; while (p !== null && d < 6) { d += 1; p = byId.get(p)?.parent ?? null; } depth.set(s.id, d); }
    return { all: symbols.filter((s) => s.kind !== "variable" || symbols.length < 80), depth };
  }, [file]);
  const q = query.trim().toLowerCase(), shown = useMemo(() => all.filter((s) => s.name.toLowerCase().includes(q)), [all, q]);
  const here = all.filter((s) => s.start <= cursor && s.end >= cursor).at(-1)?.id, at = shown.findIndex((s) => s.id === here);
  // eslint-disable-next-line react-hooks/incompatible-library -- as in the file tree
  const list = useVirtualizer({ count: shown.length, getScrollElement: () => box.current, estimateSize: () => 28, overscan: 12 });
  useEffect(() => { if (at >= 0) list.scrollToIndex(at, { align: "auto" }); }, [at, list]);
  if (!file) return <Waiting className="p-3" lines={4} />;
  if (!all.length) return <Empty className="px-3" title={say("left.no-symbols-in-this-file")}>{file.parsed ? say("left.it-defines-no-functions-types-or") : file.note || say("left.this-file-type-is-read-as")}</Empty>;
  const row = (s: FileSymbol) => (
    <button type="button" data-testid="outline-item" data-line={s.start} {...symbolProps({ ...s, path: file.path })} title={s.signature || s.name} aria-current={here === s.id || undefined} onClick={() => openCode(file.path, s.start, s.end)} className={cx("flex h-7 w-full items-center gap-2 rounded-md pr-2 text-left text-[0.8125rem] outline-offset-[-2px] [&_svg]:size-4 [&_svg]:shrink-0", here === s.id ? "bg-marker-wash font-medium shadow-[inset_2px_0_0_var(--marker-text)]" : "hover:bg-hover")} style={{ paddingLeft: 8 + depth.get(s.id)! * 13 }}>
      <SymbolIcon kind={s.kind} /><span className="truncate">{s.name}</span><span className="ml-auto font-mono text-2xs text-faint">{s.start}</span>
    </button>
  );
  return (
    <>
      <div className="shrink-0 p-2"><SearchInput aria-label={say("left.filter-symbols")} placeholder={say("left.filter", plural(all.length, "symbol"))} value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      <ul ref={box} className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-4">
        <li aria-hidden style={{ height: list.getVirtualItems()[0]?.start ?? 0 }} />
        {list.getVirtualItems().map((v) => <li key={shown[v.index]!.id}>{row(shown[v.index]!)}</li>)}
        <li aria-hidden style={{ height: Math.max(0, list.getTotalSize() - (list.getVirtualItems().at(-1)?.end ?? 0)) }} />
        {file.symbols_truncated && <li data-testid="outline-truncated" className="px-3 pt-2 text-xs text-muted">{say("left.this-file-is-very-large-so")}</li>}
      </ul>
    </>
  );
}

function Recent({ repo }: { repo: string }) {
  const { recent, path } = useWork(), tree = useTree(repo);
  const known = new Set(tree.data?.files.map((f) => f.path)), list = recent.filter((p) => !tree.data || known.has(p));
  return (
    <div className="min-h-0 flex-1 overflow-y-auto py-2">
      {list.length === 0 ? <p className="px-3 text-xs text-muted">{say("left.files-you-open-are-listed-here")}</p> : list.map((p) => (
        <button key={p} type="button" aria-current={p === path || undefined} onClick={() => openCode(p)} className={cx("flex w-full items-start gap-2.5 px-3 py-1.5 text-left", p === path ? "bg-marker-wash shadow-[inset_2px_0_0_var(--marker-text)]" : "hover:bg-hover")}>
          <FileGlyph path={p} className="mt-0.5" /><span className="min-w-0"><span className="block truncate text-[0.8125rem]">{baseName(p)}</span><span className="block truncate text-2xs text-faint">{folderOf(p)}</span></span>
        </button>
      ))}
    </div>
  );
}

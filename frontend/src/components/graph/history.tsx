"use client";
import { rich, say } from "@/lib/say";
import { ArrowUpRight, CornerLeftUp, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button, ButtonLink, ErrorState, IconButton, segment, segments, Skeleton } from "@/components/ui/basic";
import { CopyButton } from "@/components/ui/code";
import { FileGlyph } from "@/components/ui/glyph";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { num, plural } from "@/lib/format";
import { day, HISTORY_COMMAND, mainPeople, percent, stepOf, STEPS } from "@/lib/history";
import { useRepoData, useTree } from "@/lib/hooks";
import { codeHref, repoHref } from "@/lib/links";
import { baseName, folderOf } from "@/lib/tree";
import { HEAD, spread, tilesOf, type Tile } from "@/lib/treemap";
import type { FileHistory, History } from "@/lib/types";

type Look = "changes" | "people" | "size";
const LOOKS: [Look, string][] = [["changes", "Changes"], ["people", "People"], ["size", say("history.size-only")]];
const HUES = ["--hue-blue", "--hue-orange", "--hue-teal", "--hue-rose", "--hue-violet"], MIX = [0, 14, 32, 56, 84];
const warm = (step: number) => (step ? `color-mix(in oklab, var(--hue-orange) ${MIX[step]}%, var(--raised))` : "var(--panel)");
const tint = (hue: string, share: number) => `color-mix(in oklab, var(${hue}) ${Math.round(18 + share * 58)}%, var(--raised))`;

/** Every file as an area as large as its code, coloured by what Git remembers about it. */
export function HistoryView({ repo }: { repo: string }) {
  const params = useSearchParams(), root = params.get("path") ?? "", tree = useTree(repo), q = useRepoData<History>(repo, "history"), h = q.data;
  const [picked, setLook] = useState<Look | null>(null), [chosen, setChosen] = useState(""), [over, setOver] = useState<Tile | null>(null), [person, setPerson] = useState(""), look: Look = h && !h.available ? "size" : picked ?? "changes";
  const files = useMemo(() => tree.data?.files ?? [], [tree.data]), known = useMemo(() => new Map((h?.files ?? []).map((f) => [f.path, f])), [h]);
  const heats = useMemo(() => { const own = new Map([...known].map(([p, f]) => [p, f.heat])); return new Map([...own, ...spread(files, own)]); }, [files, known]);
  const people = useMemo(() => (h ? mainPeople(h) : []), [h]), folders = useMemo(() => new Map((h?.folders ?? []).map((f) => [f.path, f])), [h]);
  const go = (path: string) => { window.history.pushState(null, "", repoHref("architecture", repo, { view: "history", path: path || undefined })); setChosen(""); setOver(null); };
  if (tree.isError || q.isError) return <ErrorState className="m-4" error={tree.error ?? q.error} onRetry={() => { void tree.refetch(); void q.refetch(); }} />;
  if (!tree.data || !h) return <div className="flex-1 p-4"><Skeleton className="h-[60vh] w-full" /></div>;
  const crumbs = root ? root.split("/").map((name, i, all) => ({ name, path: all.slice(0, i + 1).join("/") })) : [], main = (path: string) => (known.get(path) ?? folders.get(path))?.people[0];
  const paint = (t: Tile): { background: string; strong: boolean } => {
    if (look === "changes") { const step = stepOf(heats.get(t.path) ?? 0); return { background: warm(step), strong: step === 4 }; }
    if (look === "people") {
      const who = person ? (known.get(t.path) ?? folders.get(t.path))?.people.find((p) => p.name === person) : main(t.path), at = who ? people.indexOf(who.name) : -1;
      return who ? { background: at < 0 ? "var(--hover)" : tint(HUES[at]!, who.share), strong: at >= 0 && who.share > 0.85 } : { background: "var(--panel)", strong: false };
    }
    return { background: "var(--accent-wash)", strong: false };
  };
  const file = chosen ? known.get(chosen) : undefined, lines = files.find((f) => f.path === chosen)?.lines ?? 0, told = over ?? null, facts = told && (known.get(told.path) ?? null);
  return (
    <div className="flex min-h-0 flex-1 gap-2 max-lg:flex-col max-lg:overflow-y-auto md:px-2 md:pb-2">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border-line bg-bg max-lg:min-h-[26rem] md:rounded-xl md:border md:shadow-sheet">
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-3 py-2.5">
          {h.available && <div role="radiogroup" aria-label={say("history.colour")} onKeyDown={arrows()} className={cx(segments, "flex bg-panel")}>{LOOKS.map(([id, label]) => <button key={id} type="button" role="radio" aria-checked={look === id} tabIndex={look === id ? 0 : -1} data-testid={`history-look-${id}`} onClick={() => setLook(id)} className={cx(segment(look === id), "px-3 py-1 text-xs")}>{label}</button>)}</div>}
          <nav aria-label={say("history.folder")} data-testid="history-crumbs" className="flex min-w-0 flex-wrap items-center text-xs">
            <button type="button" onClick={() => go("")} disabled={!root} className={cx("rounded-sm px-1", root ? "text-muted hover:text-text" : "font-medium")}>{say("history.all-files")}</button>
            {crumbs.map((c, i) => <span key={c.path} className="flex items-center"><span aria-hidden className="text-faint">/</span><button type="button" disabled={i === crumbs.length - 1} onClick={() => go(c.path)} className={cx("rounded-sm px-1", i === crumbs.length - 1 ? "font-medium" : "text-muted hover:text-text")}>{c.name}</button></span>)}
          </nav>
          {root && <IconButton label={say("history.one-folder-up")} className="size-7" onClick={() => go(folderOf(root))}><CornerLeftUp className="size-3.5" /></IconButton>}
        </div>
        <Tiles files={files} root={root} paint={paint} chosen={chosen} onOver={setOver} onFile={setChosen} onFolder={go} label={(t) => { const f = known.get(t.path); return `${t.path}, ${plural(t.lines, "line")}${f ? `, ${plural(f.commits, "change")}` : ""}`; }} />
        <div className="flex min-h-11 shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-3 py-2 text-xs" data-testid="history-legend">
          {told ? <p className="min-w-0 truncate"><span className="font-mono">{told.path}</span><span className="text-muted">, {plural(told.lines, "line")}{told.folder ? ` in ${plural(told.files, "file")}` : ""}{facts ? `. ${facts.why}` : ""}</span></p>
            : look === "changes" ? <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-muted">{STEPS.map((name, i) => <li key={name} className="flex items-center gap-1.5"><span aria-hidden className="size-3 rounded-[3px] border border-line-strong/40" style={{ background: warm(i) }} />{name}</li>)}</ul>
              : look === "people" ? <ul className="flex flex-wrap items-center gap-1 text-muted">{people.map((name, i) => <li key={name}><button type="button" aria-pressed={person === name} onClick={() => setPerson(person === name ? "" : name)} className={cx("flex items-center gap-1.5 rounded-md px-2 py-1 transition-colors hover:bg-hover", person === name && "bg-hover text-text")}><span aria-hidden className="size-3 rounded-[3px]" style={{ background: tint(HUES[i]!, 1) }} />{name}</button></li>)}<li className="px-2">{say("history.the-stronger-the-colour-the-larger")}</li></ul>
                : <p className="text-muted">{say("history.each-area-is-as-large-as")}</p>}
        </div>
      </div>
      <aside data-testid="history-panel" aria-label={say("history.what-the-history-shows")} className="shrink-0 overflow-y-auto border border-line bg-panel p-5 shadow-sheet max-lg:overflow-visible md:rounded-xl lg:w-[22rem]">
        {chosen ? <OneFile repo={repo} path={chosen} lines={lines} f={file} h={h} close={() => setChosen("")} choose={setChosen} /> : h.available ? <Whole h={h} root={root} choose={setChosen} /> : <NoHistory repo={repo} />}
      </aside>
    </div>
  );
}

function Tiles({ files, root, paint, chosen, onOver, onFile, onFolder, label }: { files: Parameters<typeof tilesOf>[0]; root: string; paint: (t: Tile) => { background: string; strong: boolean }; chosen: string; onOver: (t: Tile | null) => void; onFile: (path: string) => void; onFolder: (path: string) => void; label: (t: Tile) => string }) {
  const box = useRef<HTMLDivElement>(null), [size, setSize] = useState([0, 0]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(([e]) => setSize([Math.floor(e!.contentRect.width), Math.floor(e!.contentRect.height)]));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  const tiles = useMemo(() => tilesOf(files, root, size[0]!, size[1]!), [files, root, size]);
  return (
    <div className="min-h-0 flex-1 p-2">
      <div ref={box} data-testid="history-tiles" className="relative h-full w-full" onPointerLeave={() => onOver(null)}>
        {size[0]! > 0 && !tiles.length && <p className="p-6 text-muted">{say("history.there-are-no-files-in-this")}</p>}
        {tiles.map((t) => {
          const at = { left: t.x, top: t.y, width: Math.max(1, t.width - 1.5), height: Math.max(1, t.height - 1.5) }, wide = t.width > 46 && t.height > 17;
          if (t.open) return (
            <div key={t.path} className="absolute rounded-md border border-line bg-canvas/70" style={at}>
              <button type="button" aria-label={say("history.look-only-at", label(t))} onPointerEnter={() => onOver(t)} onFocus={() => onOver(t)} onClick={() => onFolder(t.path)} style={{ height: HEAD - 2 }} className="block w-full truncate rounded-t-md px-1.5 text-left text-2xs font-medium text-muted hover:bg-hover hover:text-text">{t.name}</button>
            </div>
          );
          const c = paint(t);
          return <button key={t.path} type="button" tabIndex={wide ? 0 : -1} data-testid="history-tile" data-path={t.path} aria-label={label(t)} aria-pressed={t.folder ? undefined : chosen === t.path} onPointerEnter={() => onOver(t)} onFocus={() => onOver(t)} onClick={() => (t.folder ? onFolder(t.path) : onFile(t.path))} style={{ ...at, background: c.background }}
            className={cx("absolute flex items-start overflow-hidden rounded-[3px] px-1 pt-0.5 text-left text-2xs leading-4 hover:z-10 hover:outline-2 hover:outline-line-strong focus-visible:z-10", c.strong ? "text-bg" : "text-text", t.folder && "border border-dashed border-line-strong/50", chosen === t.path && "z-10 outline-3 outline-marker-text")}>
            {wide && <span className="block truncate">{t.name}</span>}
          </button>;
        })}
      </div>
    </div>
  );
}

const Row = ({ path, note, onClick, aside }: { path: string; note: ReactNode; onClick: () => void; aside?: ReactNode }) => (
  <li><button type="button" onClick={onClick} className="-mx-2 flex w-[calc(100%+1rem)] items-start gap-2.5 rounded-md px-2 py-1.75 text-left transition-colors hover:bg-hover"><FileGlyph path={path} className="mt-0.5" /><span className="min-w-0 flex-1"><span className="block truncate font-mono text-xs font-medium" title={path}>{baseName(path)}</span><span className="block text-xs text-muted">{note}</span></span>{aside}</button></li>
);
const Title = ({ children }: { children: ReactNode }) => <h3 className="mt-6 mb-1 text-xs font-medium text-faint">{children}</h3>;

function Whole({ h, root, choose }: { h: History; root: string; choose: (path: string) => void }) {
  const [all, setAll] = useState(false), inside = (p: string) => !root || p.startsWith(`${root}/`), busy = h.files.filter((f) => inside(f.path) && f.heat > 0).sort((a, b) => b.heat - a.heat), pairs = h.together.filter((t) => inside(t.a) && inside(t.b)), hidden = pairs.filter((t) => !t.linked);
  const alone = busy.filter((f) => f.single && f.heat >= 0.5).length;
  return (
    <>
      <h2 className="text-base font-semibold tracking-[-0.01em]">{root ? say("history.history-of", baseName(root)) : say("history.what-git-remembers")}</h2>
      <p className="mt-1 text-[0.8125rem] text-muted">{rich("history.by-to-recent-means-the-six", plural(h.commits, "commit"), plural(h.people, "person", "people"), day(h.from), day(h.to))}</p>
      <Title>{say("history.busiest-files")}</Title>
      {busy.length ? <ol data-testid="history-busy">{busy.slice(0, all ? 40 : 7).map((f) => <Row key={f.path} path={f.path} note={f.why} onClick={() => choose(f.path)} />)}</ol> : <p className="text-[0.8125rem] text-muted">{say("history.no-file-here-has-a-recorded")}</p>}
      {busy.length > 7 && <Button size="sm" className="mt-1" onClick={() => setAll(!all)}>{all ? say("history.show-fewer") : say("history.show-more")}</Button>}
      {alone > 0 && <p className="mt-3 border-l-2 border-line-strong pl-3 text-[0.8125rem] text-muted">{rich("history.changed-almost-only-by-one-person", alone === 1 ? say("history.one-of-the-busy-files-was") : say("history.of-the-busy-files-were", num(alone)))}</p>}
      {pairs.length > 0 && <><Title>{say("history.files-that-change-together")}</Title>
        <ul>{(hidden.length ? hidden : pairs).slice(0, 6).map((t) => <li key={`${t.a}\n${t.b}`} className="border-b border-line py-2 text-xs last:border-0"><button type="button" onClick={() => choose(t.a)} className="block max-w-full truncate rounded-sm font-mono hover:underline" title={t.a}>{baseName(t.a)}</button><button type="button" onClick={() => choose(t.b)} className="block max-w-full truncate rounded-sm font-mono hover:underline" title={t.b}>{baseName(t.b)}</button><span className="text-muted">{rich("history.times-together", t.times)}{t.linked ? "" : say("history.although-the-code-shows-no-link")}</span></li>)}</ul></>}
      {h.limits.map((x) => <p key={x} className="mt-4 text-xs text-faint">{x}</p>)}
    </>
  );
}

function OneFile({ repo, path, lines, f, h, close, choose }: { repo: string; path: string; lines: number; f?: FileHistory; h: History; close: () => void; choose: (path: string) => void }) {
  const pairs = h.together.filter((t) => t.a === path || t.b === path).slice(0, 6);
  return (
    <div data-testid="history-file">
      <div className="flex items-start gap-3"><div className="min-w-0 flex-1"><h2 className="font-mono text-sm font-semibold break-all">{baseName(path)}</h2><p className="mt-0.5 text-xs break-all text-faint">{folderOf(path) || say("history.top-folder")}, {plural(lines, "line")}</p></div><IconButton label={say("history.close")} className="-mt-0.5 -mr-1" onClick={close}><X className="size-4" /></IconButton></div>
      <div className="mt-3 flex flex-wrap gap-2"><ButtonLink size="sm" variant="primary" href={codeHref(repo, path)}>{say("history.read-the-code")}<ArrowUpRight className="size-3.5" /></ButtonLink><ButtonLink size="sm" href={repoHref("architecture", repo, { view: "map", show: path })}>{say("history.show-on-the-map")}</ButtonLink></div>
      {f ? <>
        <p className="mt-4 text-[0.8125rem]">{f.why}</p>
        <dl className="mt-3 grid grid-cols-3 gap-2 border-y border-line py-3 text-xs">{([["Changes", num(f.commits)], ["Recent", num(f.recent)], ["Last", day(f.last)]] as const).map(([k, v]) => <div key={k}><dt className="text-faint">{k}</dt><dd className="mt-0.5 font-medium">{v}</dd></div>)}</dl>
        <Title>{say("history.who-changed-it")}</Title>
        <ul className="grid gap-2.5">{f.people.map((p) => <li key={p.name} className="text-xs"><div className="flex justify-between gap-3"><span className="truncate font-medium">{p.name}</span><span className="shrink-0 text-muted">{percent(p.share)}, {plural(p.commits, "commit")}</span></div><div aria-hidden className="mt-1 h-1.5 rounded-full bg-hover"><div className="h-full rounded-full bg-accent" style={{ width: percent(p.share) }} /></div></li>)}</ul>
        <p className="mt-2.5 text-xs text-faint">{say("history.share-of-all-lines-changed-so")}</p>
      </> : <p className="mt-4 text-[0.8125rem] text-muted">{h.available ? say("history.the-recorded-history-does-not-mention") : say("history.add-the-git-history-to-see")}</p>}
      {pairs.length > 0 && <><Title>{say("history.usually-changes-together-with")}</Title><ul>{pairs.map((t) => { const other = t.a === path ? t.b : t.a; return <Row key={other} path={other} onClick={() => choose(other)} note={say("history.times", t.times, t.linked ? "" : say("history.no-link-in-the-code"))} />; })}</ul></>}
    </div>
  );
}

export function HistoryCommand() {
  return <div className="flex items-start gap-2 rounded-lg border border-line bg-bg p-3"><code data-testid="history-command" className="min-w-0 flex-1 text-2xs leading-relaxed break-all">{HISTORY_COMMAND}</code><CopyButton text={HISTORY_COMMAND} label={say("history.copy-the-command")} /></div>;
}

function NoHistory({ repo }: { repo: string }) {
  return (
    <div data-testid="history-none">
      <h2 className="text-base font-semibold tracking-[-0.01em]">{say("history.add-the-git-history")}</h2>
      <p className="mt-1.5 text-[0.8125rem] text-muted">{say("history.the-areas-show-how-large-each")}</p>
      <ol className="mt-4 grid gap-4 text-[0.8125rem]">
        <li><p className="mb-1.5">{rich("history.run-this-in-the-folder-of", <span className="font-medium">1.</span>, <code className="font-mono text-xs">history.txt</code>)}</p><HistoryCommand /></li>
        <li>{rich("history.on-the-open-the-menu-beside", <span className="font-medium">2.</span>, <Link className="underline underline-offset-3" href={repoHref("repo", repo)}>{say("history.overview-page")}</Link>)}</li>
      </ol>
      <p className="mt-4 text-xs text-faint">{say("history.it-holds-names-dates-and-numbers")}</p>
    </div>
  );
}

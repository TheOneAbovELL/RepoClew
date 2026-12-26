"use client";
import { rich, say } from "@/lib/say";
import { ChevronRight, Download, Layers, List, Table2, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import { Observations } from "@/components/app/observations";
import { Button, ErrorState, IconButton, segment, segments, Skeleton } from "@/components/ui/basic";
import { PAGE_ICON } from "@/components/ui/glyph";
import { arrows } from "@/lib/arrows";
import { cx } from "@/lib/cx";
import { num, plural } from "@/lib/format";
import { message } from "@/lib/api";
import { local, useMedia, usePrefs, useRepo, useRepoData } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { RelationKey } from "@/components/graph/cable";
import { pastedPaths, usePasted } from "@/components/graph/pasted";
import { drawMap, save, toPicture } from "@/lib/draw-map";
import { Menu, toastError } from "@/components/ui/overlay";
import { boxOf, edgeId, keysTo, marksOf, strongest } from "@/lib/map";
import { countFamilies, type Family } from "@/lib/relations";
import { baseName } from "@/lib/tree";
import type { Compare, Impact, MapData, MapNode, PathImpact, TechnologyPlaces, Tour, ArchitectureLesson } from "@/lib/types";
import { Canvas, LINES } from "./canvas";
import { Beside } from "./beside";
import { EdgePanel, MapList, NodePanel, WayPanel } from "./panel";
import { LinkTable } from "./table";
import { TourPanel } from "./tour";
import { hasDiagram, LessonDiagram } from "@/components/learn/diagram";
import { LessonPanel } from "@/components/learn/architecture-lesson";
import { usePlace } from "@/components/learn/place";

type Form = "map" | "table" | "list";
const FORMS = [["map", "Map", PAGE_ICON.architecture], ["table", "Table", Table2], ["list", "List", List]] as const;
const chip = "rounded-md border border-line bg-bg px-2.5 py-1 text-2xs text-muted shadow-key", link = "rounded-sm text-text underline underline-offset-3";

/** One canvas from the whole system down to a function. What is open, and what is looked at, is in the address, so that it can be shared and gone back to. */
export function MapView({ repo, goTo }: { repo: string; goTo: (view: "impact" | "calls", symbol: number, path?: string) => void }) {
  const params = useSearchParams(), root = params.get("root") ?? "", show = params.get("show") ?? "", mark = params.get("mark") ?? "", every = params.get("all") === "1", tour = params.get("tour") ?? "", stop = Math.max(0, Number(params.get("stop")) || 0);
  const asked = params.get("open"), open = useMemo(() => (asked ?? (show ? keysTo(show).join(",") : "")).split(",").filter(Boolean), [asked, show]);
  const q = useRepoData<MapData>(repo, "map", { open: open.join(","), root, ...(every ? { edges: "all" } : {}) }, { keep: true }), d = q.data;
  const phone = useMedia("(max-width: 767px)"), narrow = useMedia("(max-width: 1023px)"), [picked, setForm] = useState<Form | null>(null), form = picked ?? (phone ? "list" : "map");
  const [read, setRead] = useState(() => local.get("rc-map-read") === "1");
  const [chosenKey, setChosen] = useState<string | null>(null), [line, setLine] = useState<string | null>(null), [from, setFrom] = useState<string | null>(null), [way, setWay] = useState<{ from: string; to: string } | null>(null), [aim, setAim] = useState<"way" | "beside">("way"), [pair, setPair] = useState<{ a: string; b: string } | null>(null), [full, setFull] = useState(false), [only, setOnly] = useState<Family | null>(null), [pointed, setPointed] = useState<Family | null>(null), [focus, setFocus] = useState<string | null>(null);
  const overlay = useMarks(repo, mark), marks = useMemo(() => (d && overlay.paths ? marksOf(d.nodes, overlay.paths) : null), [d, overlay.paths]), info = useRepo(repo), notes = info.data?.overview.observations ?? [];
  const techs = useRepoData<TechnologyPlaces[]>(repo, "technologies/places", undefined, { keep: true });
  // A technology filters: what it does not touch fades. Changes and impact only mark.
  const held = useMemo(() => { if (!mark.startsWith("tech:") || !d || !marks) return null; const up = new Map(d.nodes.map((n) => [n.key, n.parent])), out = new Set<string>(); for (const k of marks.keys()) for (let p: string | undefined = k; p; p = up.get(p)) out.add(p); return out; }, [mark, d, marks]);
  const guide = useRepoData<Tour>(repo, `tours/${tour}`, undefined, { enabled: !!tour }), place = guide.data?.stops[stop]?.path ?? "", [led, setLed] = useState("");
  // The lesson: each chapter opens what it speaks about and lights it. Its number is in the address.
  const learn = Number(params.get("learn")) || 0, level = usePrefs((s) => s.level), lesson = useRepoData<ArchitectureLesson>(repo, "architecture-lesson", { level }, { enabled: learn > 0, keep: true }), chapters = lesson.data?.chapters ?? [], turn = Math.min(learn, Math.max(1, chapters.length)) - 1, chapter = learn ? chapters[turn] : undefined;
  const [taught, setTaught] = useState(""), [looked, setLooked] = useState<string[] | null>(null), [whole, setWhole] = useState(false), drawn = !!chapter && !whole && hasDiagram(chapter), wanted = chapter ? chapter.open.filter((k) => !open.includes(k)) : [];
  usePlace(repo, chapter ? { title: say("map-view.how-it-is-built", chapter.title), kind: "architecture", target: { chapter: learn } } : null);
  if (d && chapter && taught !== chapter.key && !wanted.length && !q.isPlaceholderData) { setTaught(chapter.key); setLooked(null); setChosen(null); setLine(null); setWay(null); setFocus(chapter.focus.length === 1 && d.nodes.some((n) => n.key === chapter.focus[0]) ? chapter.focus[0]! : null); }
  // Each stop of a tour opens the map as far as its file, once. What a person opens beside it stays open.
  const here = `${tour}:${stop}`, group = d?.nodes.find((n) => n.kind === "group" && !n.open && n.holds?.includes(place))?.key, missing = place ? [...keysTo(place), ...(group ? [group] : [])].filter((k) => !open.includes(k)) : [];
  if (d && place && led !== here && !q.isPlaceholderData && !missing.length) { const at = boxOf(d.nodes, place); setLed(here); setChosen(at?.key ?? null); setLine(null); setWay(null); setFocus(at?.key ?? null); }
  // A link may name a file. The box that holds it is chosen once the map is there.
  const [shown, setShown] = useState("");
  if (d && show && shown !== show && !q.isPlaceholderData) { const at = boxOf(d.nodes, show); setShown(show); setChosen(at?.key ?? null); setFocus(at && !at.open ? at.parent || null : (at?.key ?? null)); }

  const go = (next: { open?: string[]; root?: string; mark?: string | null; all?: boolean; tour?: string; stop?: number; learn?: number }, push = false) => {
    const href = repoHref("architecture", repo, { view: "map", root: (next.root ?? root) || undefined, open: (next.open ?? open).join(",") || undefined, mark: (next.mark === null ? "" : next.mark ?? mark) || undefined, all: (next.all ?? every) ? 1 : undefined, tour: (next.tour ?? tour) || undefined, stop: (next.tour ?? tour) ? (next.stop ?? stop) || undefined : undefined, learn: (next.learn ?? learn) || undefined });
    window.history[push ? "pushState" : "replaceState"](null, "", href);
  };
  useEffect(() => { if (place && led !== here && missing.length) go({ open: [...new Set([...open, ...missing])] }); });
  useEffect(() => { if (chapter && taught !== chapter.key && wanted.length) go({ open: [...new Set([...open, ...wanted])] }); });
  const lit = useMemo(() => {
    const keys = looked ?? (chapter && !chosenKey ? chapter.focus : null);
    if (!learn || !d || !keys?.length) return null;
    const up = new Map(d.nodes.map((n) => [n.key, n.parent])), out = new Set<string>();
    for (const k of keys) { const at = up.has(k) ? k : boxOf(d.nodes, k.replace(/^symbol:|#.*$/g, ""))?.key; for (let p = at; p; p = up.get(p)) out.add(p); }
    for (const n of d.nodes) for (let p = n.parent; p; p = up.get(p) ?? "") if (keys.includes(p)) { out.add(n.key); break; }
    return out.size ? out : null;
  }, [learn, d, chapter, looked, chosenKey]);
  const seen = useMemo(() => {
    const keys = looked ?? chapter?.focus;
    if (!learn || !d || !keys?.length || wanted.length) return null;
    const known = new Set(d.nodes.map((n) => n.key));
    return new Set(keys.map((k) => (known.has(k) ? k : (boxOf(d.nodes, k.replace(/^symbol:|#.*$/g, ""))?.key ?? ""))).filter(Boolean));
  }, [learn, d, chapter, looked, wanted.length]);
  const choose = (key: string | null) => {
    if (from && key && key !== from) { if (aim === "way") setWay({ from, to: key }); else setPair({ a: from, b: key }); setFrom(null); setChosen(null); setLine(null); return; }
    setChosen(key); setLine(null); setWay(null); setPair(null);
  };
  const toggle = (n: MapNode) => { if (n.kind === "outside" || !n.children) return; const on = open.includes(n.key) || n.open; go({ open: on ? open.filter((k) => k !== n.key) : [...open, n.key] }); setLine(null); setFocus(on ? n.parent || null : n.key); };
  const into = (key: string) => { go({ root: key, open: [] }, true); setChosen(null); setFocus(null); setLine(null); setWay(null); };
  const families = useMemo(() => (d ? countFamilies(strongest(d.edges, full ? Infinity : LINES).map((e) => e.kinds)) : []), [d, full]), family = pointed ?? (families.some((f) => f.family === only) ? only : null);
  const node = d?.nodes.find((n) => n.key === chosenKey), edge = d?.edges.find((e) => edgeId(e) === line);
  const steps = useRepoData<{ paths: { steps: { from: { path: string }; to: { path: string } }[] }[] }>(repo, "connection", way ?? { from: "", to: "" }, { enabled: !!way });
  const wayKeys = useMemo(() => {
    if (!way || !d) return null;
    const keys = new Set([way.from, way.to]), up = new Map(d.nodes.map((n) => [n.key, n.parent]));
    for (const s of steps.data?.paths[0]?.steps ?? []) for (const p of [s.from.path, s.to.path]) { const b = boxOf(d.nodes, p); if (b) keys.add(b.key); }
    for (const k of [...keys]) for (let p = up.get(k); p; p = up.get(p)) keys.add(p);
    return keys;
  }, [way, d, steps.data]);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const at = (e.target as HTMLElement).closest<HTMLElement>(".react-flow__node")?.dataset.id, n = d?.nodes.find((x) => x.key === at);
    if (e.key === "Enter" && n) toggle(n);
    else if (e.key === "Escape" && (from || way || chosenKey || line)) { setFrom(null); choose(null); }
    else if (e.key === "Backspace" && d) {
      const inside = d.nodes.find((x) => x.key === (node?.open ? node.key : node?.parent));
      if (inside) { toggle(inside); setChosen(inside.key); } else if (d.crumbs.length > 1) into(d.crumbs.at(-2)!.key);
    } else return;
    e.preventDefault();
    e.stopPropagation();
  };
  if (q.isError) return <ErrorState className="m-4" error={q.error} onRetry={() => void q.refetch()} />;
  if (!d) return <div className="flex-1 p-4"><Skeleton className="h-[60vh] w-full" /></div>;
  const name = (key: string) => d.nodes.find((n) => n.key === key)?.label ?? baseName(key), linked = d.edges.length, cut = form === "map" && !full && linked > LINES;
  const file = `${(info.data?.name ?? "map").replace(/[^\w.-]+/g, "-")}-map`, drawing = () => {
    const style = getComputedStyle(document.documentElement), version = info.data?.version;
    return drawMap(d, info.data?.name ?? "Map", [root, version ? `Version ${version.number}` : "", linked > LINES && !full ? say("map-view.the-strongest-of-links-dashed-lines", LINES, num(linked)) : say("map-view.dashed-lines-are-inferred")].filter(Boolean).join(". "), (n) => style.getPropertyValue(n).trim(), full ? Infinity : LINES);
  };
  return (
    <div className="relative flex min-h-0 flex-1 gap-2 max-lg:flex-col md:px-2 md:pb-2" onKeyDownCapture={onKey}>
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border-line bg-bg md:rounded-xl md:border md:shadow-sheet" aria-busy={q.isPlaceholderData}>
        <div className="relative order-2 min-h-0 flex-1">{drawn ? <LessonDiagram c={chapter!} map={d} chosen={looked?.length === 1 ? looked[0]! : null} pair={looked?.length === 2 ? looked : null} choose={(k) => setLooked(k ? [k] : null)} small={phone} /> : form === "map" ? <div data-testid="arch-graph" data-root={root} className={cx("absolute inset-0", from && "[&_.react-flow__node]:cursor-crosshair")}><Canvas d={d} chosen={chosenKey ?? from} link={line} way={wayKeys ?? lit ?? held} show={seen} marks={marks} word={overlay.word} all={full} down={narrow} focus={focus} family={family} held={families.some((f) => f.family === only) ? only : null} onChoose={choose} onLink={(id) => { setLine(id); setChosen(null); setWay(null); }} onToggle={toggle} /><RelationKey list={families} only={only} onOnly={setOnly} onOver={setPointed} inferred={d.edges.some((e) => e.certainty === "inferred")} /></div>
          : form === "table" ? <LinkTable d={d} chosen={chosenKey} link={line} onChoose={choose} onLink={(id) => { setLine(id); setChosen(null); setWay(null); }} onToggle={toggle} />
            : <MapList d={d} chosen={chosenKey} onChoose={choose} onToggle={toggle} marks={marks} />}</div>
        {drawn && <div className="absolute top-3 left-3 z-10"><Button size="sm" data-testid="lesson-map" onClick={() => setWhole(true)}>{say("map-view.show-it-on-the-whole-map")}</Button></div>}
        <div hidden={drawn} className={cx("order-1 flex flex-wrap items-center gap-2", drawn && "hidden!", form === "map" || drawn ? "pointer-events-none absolute inset-x-3 top-3 z-10 [&>*]:pointer-events-auto" : "shrink-0 border-b border-line px-3 py-2.5")}>
          <div role="radiogroup" aria-label={say("map-view.form")} onKeyDown={arrows()} className={cx(segments, "flex bg-panel")}>{FORMS.map(([id, label, Icon]) => <button key={id} type="button" role="radio" aria-checked={form === id} tabIndex={form === id ? 0 : -1} data-testid={`map-form-${id}`} onClick={() => setForm(id)} className={cx("flex items-center gap-1.5 px-2.5 py-1 text-xs", segment(form === id))}><Icon className="size-3.5" />{label}</button>)}</div>
          <nav aria-label={say("map-view.where-you-are-on-the-map")} data-testid="map-crumbs" className="flex min-w-0 items-center rounded-md border border-line bg-bg px-1.5 text-xs shadow-key">{d.crumbs.map((c, i) => <span key={c.key} className="flex min-w-0 items-center">{i > 0 && <ChevronRight className="size-3 text-faint" aria-hidden />}<button type="button" aria-current={i === d.crumbs.length - 1 ? "location" : undefined} onClick={() => into(c.key)} className={cx("truncate rounded-sm px-1 py-1", i === d.crumbs.length - 1 ? "font-medium" : "text-muted hover:text-text")}>{c.label}</button></span>)}</nav>
          {cut && <span className={chip}>{rich("map-view.the-strongest-of-links", LINES, num(linked), <button type="button" className={link} onClick={() => setFull(true)}>{say("map-view.draw-all")}</button>)}</span>}
          {(d.hidden.edges > 0 || every) && <span data-testid="map-hidden" className={chip}>{every ? say("map-view.all-links-are-included") : say("map-view.left-out-a-way-over-other", num(d.hidden.edges), d.hidden.edges === 1 ? "link is" : "links are", d.hidden.edges === 1 ? "it" : "them")}<button type="button" className={link} onClick={() => go({ all: !every })}>{every ? say("map-view.leave-out-what-others-explain") : say("map-view.include-them")}</button></span>}
          {(d.truncated || d.hidden.nodes > 0) && <span className={chip}>{rich("map-view.choose-a-folder-and-look-only", d.hidden.nodes ? say("map-view.more-parts-do-not-fit-here", num(d.hidden.nodes)) : say("map-view.not-everything-fits-here"))}</span>}
          {!!chapter && whole && hasDiagram(chapter) && <Button size="sm" onClick={() => setWhole(false)}>{say("map-view.only-the-parts-of-this-chapter")}</Button>}
          {form === "map" && <Menu align="start" trigger={<Button size="sm" data-testid="map-save"><Download className="size-3.5" />{say("map-view.save")}</Button>} items={[
            { label: say("map-view.drawing-svg"), testid: "map-save-svg", onSelect: () => save(`${file}.svg`, new Blob([drawing()], { type: "image/svg+xml" })) },
            { label: say("map-view.picture-png"), testid: "map-save-png", onSelect: () => void toPicture(drawing()).then((b) => save(`${file}.png`, b), toastError) }]} />}
          <Menu align="start" trigger={<Button size="sm" data-testid="map-technology"><Layers className="size-3.5" />{say("map-view.technology")}</Button>} items={!techs.data ? [{ heading: say("map-view.looking-at-the-files") }] : !techs.data.length ? [{ heading: say("map-view.no-technology-was-recognised") }] : [...techs.data].sort((a, b) => Number(b.main) - Number(a.main) || b.paths.length - a.paths.length).slice(0, 24).map((t) => ({ label: `${t.name} (${num(t.paths.length)})`, testid: `map-tech-${t.id}`, onSelect: () => go({ mark: `tech:${t.id}` }) }))} />
          {open.length > 0 && <Button size="sm" onClick={() => { go({ open: [] }); setChosen(null); setFocus(null); }}>{say("map-view.close-all")}</Button>}
        </div>
        {(from || overlay.bar) && (
          <div role="status" data-testid={from ? "map-connecting" : "map-overlay"} className="absolute inset-x-3 bottom-16 z-20 mx-auto flex w-fit max-w-full flex-wrap items-center gap-2 rounded-xl bg-raised py-2 pr-2 pl-3.5 text-[0.8125rem] shadow-pop max-md:inset-x-2">
            {from ? <><span>{aim === "way" ? <>{rich("map-view.choose-the-other-end-how-does", <span className="font-medium">{name(from)}</span>)}</> : <>{rich("map-view.choose-a-folder-or-a-file", <span className="font-medium">{name(from)}</span>)}</>}</span><Button size="sm" onClick={() => setFrom(null)}>{say("map-view.cancel")}</Button></>
              : <>{overlay.bar}{!!overlay.paths?.length && <Button size="sm" onClick={() => go({ open: [...new Set([...open, ...overlay.paths!.slice(0, 15).flatMap(keysTo)])] })}>{say("map-view.open-those-parts")}</Button>}<IconButton label={say("map-view.take-it-off-the-map")} onClick={() => go({ mark: null })}><X className="size-3.5" /></IconButton></>}
          </div>
        )}
      </div>
      {pair ? <Beside repo={repo} a={pair.a} b={pair.b} close={() => setPair(null)} swap={() => setPair({ a: pair.b, b: pair.a })} /> : way ? <WayPanel repo={repo} from={way.from} to={way.to} names={name} close={() => setWay(null)} swap={() => setWay({ from: way.to, to: way.from })} choose={(p) => choose(d.nodes.find((n) => n.key === p)?.key ?? boxOf(d.nodes, p.replace(/^symbol:|#.*$/g, ""))?.key ?? null)} />
        : learn && !edge ? <LessonPanel after={repoHref("learn", repo)} lesson={lesson.data} error={lesson.error} retry={() => void lesson.refetch()} at={turn} chosen={looked?.length === 1 ? looked[0]! : chosenKey} look={(k) => { setLooked(k); setChosen(null); setLine(null); }} go={(i) => { setLooked(null); setChosen(null); go({ learn: i + 1 }, true); }} close={() => { setLooked(null); go({ learn: 0 }); }} />
        : tour && (!node || node.key === boxOf(d.nodes, place)?.key) && !edge ? <TourPanel repo={repo} tour={guide.data} error={guide.error} retry={() => void guide.refetch()} at={Math.min(stop, Math.max(0, (guide.data?.stops.length ?? 1) - 1))} go={(i) => { setChosen(null); go({ stop: i }, true); }} close={() => { go({ tour: "", open }); setChosen(null); }} />
        : edge ? <EdgePanel d={d} e={edge} close={() => setLine(null)} choose={choose} />
          : node ? <NodePanel key={node.key} d={d} n={node} close={() => choose(null)} choose={choose} toggle={() => toggle(node)} into={() => into(node.key)} connect={() => { setAim("way"); setFrom(node.key); setFocus(null); }} compare={() => { setAim("beside"); setFrom(node.key); setFocus(null); }} mark={marks?.has(node.key) && overlay.word ? say("map-view.here", marks.get(node.key)!.upTo ? say("map-view.up-to") : "", num(marks.get(node.key)!.count), overlay.word) : undefined}
            impact={() => goTo("impact", node.kind === "symbol" ? node.symbol_id! : 0, node.kind === "symbol" ? undefined : node.path)} calls={() => goTo("calls", node.symbol_id!)} />
            : (notes.length > 0 || !read) && !phone && !root && <aside data-testid={notes.length ? "arch-observations" : "map-help"} aria-label={notes.length ? say("map-view.what-the-structure-shows") : say("map-view.how-to-read-this-map")} className="shrink-0 overflow-y-auto border border-line bg-panel shadow-sheet p-5 max-lg:h-[30%] md:rounded-xl lg:w-64 min-[1440px]:w-80">
              {!read && <MapHelp onRead={() => { local.set("rc-map-read", "1"); setRead(true); }} />}
              {notes.length > 0 && <><h2 className="mb-4 text-base font-semibold tracking-[-0.01em]">{say("map-view.what-the-structure-shows")}</h2><Observations repo={repo} list={notes} /></>}</aside>}
    </div>
  );
}

/** Files to colour: `changes:1-2` for what differs between two versions, `impact:28` for a symbol and `impact:src/x` for a file or folder. */
function useMarks(repo: string, mark: string): { paths: string[] | null; word: string; bar: React.ReactNode } {
  const [kind, rest] = [mark.slice(0, mark.indexOf(":")), mark.slice(mark.indexOf(":") + 1)], [first, second] = rest.split("-"), symbol = /^\d+$/.test(rest) ? rest : "", [wideFor, setWideFor] = useState(""), wide = wideFor === mark;
  const c = useRepoData<Compare>(repo, "compare", { from: first ?? "", to: second ?? "" }, { enabled: kind === "changes" }), one = useRepoData<Impact>(repo, `impact/${symbol}`, undefined, { enabled: kind === "impact" && !!symbol }), whole = useRepoData<PathImpact>(repo, "impact", { path: rest }, { enabled: kind === "impact" && !symbol });
  const tech = useRepoData<TechnologyPlaces[]>(repo, "technologies/places", undefined, { enabled: kind === "tech", keep: true });
  const pasted = usePasted((s) => (kind === "pasted" && s.repo === repo ? s.result : null));
  const lists = useMemo(() => {
    if (kind === "tech") return tech.data && { near: tech.data.find((t) => t.id === rest)?.paths ?? [], far: [] };
    if (kind === "pasted") return pasted ? pastedPaths(pasted) : { near: [], far: [] };
    if (kind === "changes") return c.data && { near: c.data.files.filter((f) => f.change !== "removed").map((f) => f.path), far: [...new Set(c.data.affected.map((a) => a.path))] };
    const levels = (symbol ? one.data : whole.data)?.levels;
    return levels && { near: [...new Set(levels.filter((l) => l.level === "direct").flatMap((l) => l.items.map((i) => i.path)))], far: [...new Set(levels.filter((l) => l.level !== "uncertain").flatMap((l) => l.items.map((i) => i.path)))] };
  }, [kind, symbol, rest, pasted, tech.data, c.data, one.data, whole.data]);
  if (!kind) return { paths: null, word: "", bar: null };
  const failed = [c, one, whole, tech].find((x) => x.isError), changes = kind !== "impact", subject = one.data?.symbol.name ?? baseName(rest);
  if (failed) return { paths: null, word: "", bar: <><span>{message(failed.error)}</span><Button size="sm" onClick={() => void failed.refetch()}>{say("map-view.try-again")}</Button></> };
  if (!lists) return { paths: null, word: "", bar: <span className="animate-pulse-soft">{say("map-view.working-out-what-to-colour")}</span> };
  if (kind === "pasted" && !pasted) return { paths: null, word: "", bar: <span>{say("map-view.the-pasted-change-is-gone-it")}</span> };
  if (kind === "tech") return { paths: lists.near, word: "with it", bar: <span>{lists.near.length ? <>{rich("map-view.is-in", <span className="font-medium">{tech.data?.find((t) => t.id === rest)?.name}</span>, plural(lists.near.length, "file"))}</> : say("map-view.this-technology-is-not-in-this")}</span> };
  const choice = (on: boolean, text: string, n: number, set: boolean) => <button type="button" role="radio" aria-checked={on} onClick={() => setWideFor(set ? mark : "")} className={cx("rounded-sm px-1.5 py-0.5 text-xs", on ? "bg-marker-wash font-medium" : "text-muted hover:text-text")}>{text} {num(n)}</button>;
  return { paths: wide ? lists.far : lists.near, word: changes ? (wide ? "affected" : "changed") : "affected", bar: <><span>{rich("map-view.files", kind === "pasted" ? say("map-view.the-pasted-change") : changes ? say("map-view.version-to", first, second) : <>{rich("map-view.if-changes", <span className="font-medium">{subject}</span>)}</>)}</span><span role="radiogroup" aria-label={say("map-view.which-files")} className="flex gap-0.5">{choice(!wide, changes ? "changed" : "directly", lists.near.length, false)}{choice(wide, changes ? say("map-view.that-use-them") : "in all", lists.far.length, true)}</span></> };
}

/** How to read the drawing, for somebody who sees one for the first time. It goes away for good once it has been read. */
function MapHelp({ onRead }: { onRead: () => void }) {
  return (
    <section data-testid="map-how" className="mb-5 rounded-lg border border-line bg-bg p-3.5 text-[0.8125rem]">
      <h2 className="mb-2 font-semibold">{say("map-view.how-to-read-this-map")}</h2>
      <ul className="grid gap-1.5 text-muted">
        <li>{say("map-view.each-box-is-a-folder-or")}</li>
        <li>{say("map-view.an-arrow-points-from-the-part")}</li>
        <li>{say("map-view.a-solid-line-is-proven-by")}</li>
        <li>{say("map-view.choose-a-box-or-a-line")}</li>
      </ul>
      <Button size="sm" className="mt-3" onClick={onRead} data-testid="map-how-done">{say("map-view.got-it")}</Button>
    </section>
  );
}

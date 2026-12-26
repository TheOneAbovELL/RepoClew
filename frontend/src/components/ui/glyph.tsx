import { AppWindow, BookOpen, BookText, Box, Boxes, Braces, CircleDot, Cloud, Code, Component, Cpu, Database, FileText, FlaskConical, Folder, Folders, Globe, Hash, LayoutDashboard, Layers, Network, Package, Plug, Settings2, SquareFunction, type LucideIcon } from "lucide-react";
import { cx } from "@/lib/cx";
import { GLYPH, hueOf, hueVar, languageOfPath, shortOf, type Hue } from "@/lib/hues";
import { hueOfLayer } from "@/lib/relations";

const part = (hue: Hue, share: number, rest: string) => `color-mix(in srgb, ${hueVar(hue)} ${share * 100}%, ${rest})`;
const ground = (hue: Hue) => `color-mix(in srgb, ${hueVar(hue)} var(--tile), transparent)`;

/** A file, told by two letters of its language. Decoration: the name stands beside it. */
export function FileGlyph({ path = "", language, test, className }: { path?: string; language?: string; test?: boolean; className?: string }) {
  const known = language || languageOfPath(path), short = known && known !== "text" ? shortOf(known) : "", hue: Hue = known ? hueOf(known) : "slate";
  return (
    <span aria-hidden style={{ color: part(hue, GLYPH.letters, "var(--text)"), background: ground(hue) }} className={cx("inline-flex size-4 shrink-0 items-center justify-center rounded-[4px] font-mono text-[0.5625rem] leading-none font-bold tracking-tighter select-none", className)}>
      {test ? <FlaskConical className="size-2.5!" /> : short || <FileText className="size-2.5!" />}
    </span>
  );
}

const KINDS: [RegExp, LucideIcon, Hue][] = [
  [/endpoint|route|request|client/, Globe, "violet"], [/component/, Component, "rose"], [/function|method|constructor/, SquareFunction, "blue"], [/class|struct|interface|trait|enum|record|type|protocol/, Box, "slate"],
  [/table|model|entity|data/, Database, "teal"], [/heading/, Hash, "slate"], [/variable|constant|parameter/, CircleDot, "slate"], [/package/, Package, "blue"], [/folder|module/, Folder, "slate"], [/group|layer/, Layers, "slate"], [/outside|external/, Cloud, "slate"],
];
/** The shape says what kind of thing it is, the colour repeats it. */
export function SymbolIcon({ kind, className }: { kind: string; className?: string }) {
  const [, Icon, hue] = KINDS.find(([test]) => test.test(kind)) ?? [null, Braces, "slate" as Hue];
  return <Icon className={className} style={{ color: hueVar(hue) }} aria-hidden />;
}

/** The same on a small tile, for places with room. */
export function KindTile({ kind, className }: { kind: string; className?: string }) {
  const hue = KINDS.find(([test]) => test.test(kind))?.[2] ?? "slate";
  return <span aria-hidden style={{ background: ground(hue) }} className={cx("inline-flex size-7 shrink-0 items-center justify-center rounded-md", className)}><SymbolIcon kind={kind} className="size-3.5!" /></span>;
}

const LAYER_ICON: Record<string, LucideIcon> = { Interface: AppWindow, API: Plug, Feature: Component, Logic: Cpu, Data: Database, Infrastructure: Settings2, Tests: FlaskConical, Documentation: BookText, External: Cloud };
/** A part of the system in the colour of its layer. A file shows its language, a folder or a layer the sign of the layer. */
export function LayerTile({ layer, path, method, kind, icon, plain, className }: { /** Instead of the sign of the layer. */ icon?: LucideIcon; /** The sign alone, in the colour of the layer: for rows of text. */ plain?: boolean; layer: string; path?: string; method?: string; kind?: string; className?: string }) {
  const hue = hueOfLayer(layer), language = path ? languageOfPath(path) : "", Icon = icon ?? (kind === "symbol" ? SquareFunction : LAYER_ICON[layer]) ?? (kind === "group" ? Layers : Folder);
  return (
    <span aria-hidden style={plain ? { color: method || language ? part(hue, GLYPH.letters, "var(--text)") : hueVar(hue) } : { color: part(hue, GLYPH.letters, "var(--text)"), background: ground(hue) }} className={cx("inline-flex shrink-0 items-center justify-center font-mono text-2xs leading-none font-bold tracking-tight select-none", !/(^|\s)size-/.test(className ?? "") && "size-8.5", !/(^|\s)rounded-/.test(className ?? "") && "rounded-lg", className)}>
      {method ? <span className="text-[0.5625rem] tracking-tighter">{method.slice(0, 4)}</span> : language && layer !== "Tests" ? shortOf(language) : <Icon className="size-4.5" />}
    </span>
  );
}
/** The ground and the edge of a box, just enough of its layer to be seen from afar. */
export const layerCard = (layer: string, ground = 5) => { const c = hueVar(hueOfLayer(layer)); return { background: `color-mix(in srgb, ${c} ${ground}%, var(--raised))`, borderColor: `color-mix(in srgb, ${c} 42%, var(--border))` }; };

/** A plain tile for an icon that stands for a place in the application. */
export function IconTile({ icon: Icon, className }: { icon: LucideIcon; className?: string }) {
  return <span aria-hidden className={cx("inline-flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent-wash text-accent [&_svg]:size-4", className)}><Icon /></span>;
}

/** One icon for each page, wherever that page is named. */
export const PAGE_ICON = { project: Boxes, home: Folders, repo: LayoutDashboard, workspace: Code, architecture: Network, learn: BookOpen, docs: FileText } as const;

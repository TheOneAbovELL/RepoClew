"use client";
import { say } from "@/lib/say";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Fragment, useEffect, useRef } from "react";
import { IconButton, Tip } from "@/components/ui/basic";
import { symbolProps } from "@/components/ui/symbol-menu";
import { cx } from "@/lib/cx";
import { notAnalysed } from "@/lib/format";
import { useDebounced, useRepoData } from "@/lib/hooks";
import { enclosing, lineLabel, type Selection } from "@/lib/selection";
import { baseName, folderOf } from "@/lib/tree";
import { has, type DataFlow, type FileData, type FileSymbol } from "@/lib/types";
import { goToStop, select, useWork } from "@/lib/workspace";

export const IS_FUNCTION = /function|method|constructor/, IS_TYPE = /class|struct|interface|trait|enum|record|type|protocol|object/;

/** The function or type that a selection is about: the smallest one around it. */
export function subjectOf(symbols: readonly FileSymbol[], s: Selection | null): FileSymbol | null {
  if (!s || s.whole) return null;
  return enclosing(symbols, s.start).filter((x) => x.end >= s.end && (IS_FUNCTION.test(x.kind) || IS_TYPE.test(x.kind))).at(-1) ?? null;
}

/** Asks once for each function which variables can be followed in it, so that menus only offer what works there. */
export function useValues(repo: string, file: FileData | undefined, on: boolean) {
  const cursor = useWork((s) => s.cursor), path = useWork((s) => s.path), here = file?.path === path ? file : undefined;
  const fn = here ? enclosing(here.symbols, cursor).filter((s) => IS_FUNCTION.test(s.kind)).at(-1) : undefined, line = useDebounced(fn ? Math.max(fn.line, fn.start) : 0, 250);
  const able = on && !!here && has(here.capabilities.calls) && !notAnalysed(here.note), q = useRepoData<DataFlow>(repo, "data-flow", { path, line }, { enabled: able && line > 0 });
  const d = fn ? q.data : undefined, language = here?.language_name;
  useEffect(() => {
    useWork.setState({ values: d ? { names: d.names, reason: d.names.length ? "" : d.reason || say("scope.this-function-has-no-variables-to") } : fn ? null : { names: [], reason: language && !able ? say("scope.values-cannot-be-followed-in", language) : say("scope.the-cursor-is-not-inside-a") } });
  }, [d, fn, able, language]);
}

/** From the line to the whole system. Every tab on this side talks about the step that is marked. */
export function ScopeBar({ file, selection, phone }: { file: FileData | undefined; selection: Selection | null; phone: boolean }) {
  const cursor = useWork((s) => s.cursor), place = useWork((s) => s.place), box = useRef<HTMLDivElement>(null);
  const ready = file && selection?.path === file.path, line = selection && !selection.whole ? selection.start : cursor;
  const around = ready ? enclosing(file.symbols, line) : [], fn = around.filter((s) => IS_FUNCTION.test(s.kind)).at(-1), type = around.filter((s) => IS_TYPE.test(s.kind)).at(-1);
  const is = (s: FileSymbol | undefined) => !!s && !!selection && !selection.whole && selection.start === s.start && selection.end === s.end;
  const at = place?.level ?? (!selection || selection.whole ? "file" : is(fn) ? "function" : is(type) ? "class" : "line");
  useEffect(() => { // Scrolls only this row: scrollIntoView would also move the panel.
    const el = box.current, on = el?.querySelector<HTMLElement>('[aria-current="true"]');
    if (el && on) el.scrollLeft = on.offsetLeft - (el.clientWidth - on.offsetWidth) / 2;
  }, [at, selection]);
  if (!selection) return null;
  const folder = folderOf(selection.path), steps: { id: string; label: string; what: string; run: () => void; symbol?: FileSymbol; testid?: string }[] = [
    { id: "line", label: at === "line" ? lineLabel(selection.start, selection.end) : lineLabel(line, line), what: say("scope.the-selected-lines"), run: () => select(at === "line" ? selection.start : line, at === "line" ? selection.end : line) },
    ...(fn ? [{ id: "function", label: fn.name, what: fn.kind, run: () => select(fn.start, fn.end), symbol: fn }] : []),
    ...(type ? [{ id: "class", label: type.name, what: type.kind, run: () => select(type.start, type.end), symbol: type }] : []),
    { id: "file", label: baseName(selection.path), what: "File", run: () => select(1, file?.lines ?? 1, true), testid: "explain-whole-file" },
    ...(folder ? [{ id: "folder", label: baseName(folder), what: `Folder ${folder}`, run: () => useWork.setState({ place: { level: "folder", key: folder } }) }] : []),
    { id: "system", label: say("scope.system"), what: say("scope.the-whole-repository"), run: () => useWork.setState({ place: { level: "system", key: "" } }) },
  ];
  const now = steps.findIndex((s) => s.id === at);
  return (
    <div ref={box} role="group" aria-label={say("scope.what-this-side-is-about-from")} data-testid="scope" data-level={at} className={cx("relative flex shrink-0 items-center gap-0.5 overflow-x-auto border-b border-line px-3 text-xs whitespace-nowrap [scrollbar-width:none]", phone ? "h-11" : "h-10 lg:h-auto lg:min-h-10 lg:flex-wrap lg:overflow-visible lg:py-1.5")}>
      {steps.map((s, i) => (
        <Fragment key={s.id}>
          {i > 0 && <span aria-hidden className="px-0.5 text-faint">{say("scope.in")}</span>}
          <Tip label={s.what}>
            <button type="button" data-testid={`scope-${s.id}`} aria-current={s.id === at || undefined} aria-label={s.label === s.what ? s.label : `${s.label}, ${s.what}`} onClick={s.run} {...symbolProps(s.symbol && { ...s.symbol, path: selection.path })}
              className={cx("max-w-44 shrink-0 truncate rounded-sm px-2 py-0.5", phone && "py-1.5", s.id === at ? "bracketed font-medium" : "text-muted hover:bg-hover hover:text-text")}>
              <span data-testid={s.testid ?? (i === now + 1 && s.symbol ? "explain-widen" : undefined)}>{s.label}</span>
            </button>
          </Tip>
        </Fragment>
      ))}
    </div>
  );
}

export const goBack = () => { if (useWork.getState().trail.at > 0) window.history.back(); };
export const goForward = () => { const { trail } = useWork.getState(); if (trail.at < trail.stops.length - 1) window.history.forward(); };

export function BackForward() {
  const { stops, at } = useWork((s) => s.trail);
  return (
    <span className="mr-1 flex shrink-0">
      <IconButton label={say("scope.back-to-the-previous-place")} keys="alt+←" data-testid="nav-back" className="size-6" disabled={at <= 0} onClick={goBack}><ChevronLeft className="size-4" /></IconButton>
      <IconButton label={say("scope.forward-again")} keys="alt+→" data-testid="nav-forward" className="size-6" disabled={at >= stops.length - 1} onClick={goForward}><ChevronRight className="size-4" /></IconButton>
    </span>
  );
}

/** The way that led here. Appears with the first jump. */
export function TrailBar() {
  const { stops, at } = useWork((s) => s.trail), box = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const el = box.current, on = el?.querySelector<HTMLElement>('[aria-current="step"]');
    if (el && on) el.scrollLeft = on.offsetLeft + on.offsetWidth + 60 - el.clientWidth;
  }, [at, stops.length]);
  if (stops.length < 2) return null;
  const first = Math.max(0, stops.length - 30);
  return (
    <nav aria-label={say("scope.the-way-you-came")} className="flex h-8 shrink-0 items-center border-b border-line bg-panel text-xs">
      <span className="shrink-0 pl-3 text-faint max-sm:hidden">{say("scope.your-way")}</span>
      <ol ref={box} data-testid="trail" className="relative flex min-w-0 flex-1 items-center overflow-x-auto px-2 whitespace-nowrap [scrollbar-width:none]">
        {stops.slice(first).map((s, k) => {
          const i = first + k, here = i === at;
          return (
            <li key={s.id} className="flex shrink-0 items-center">
              {k > 0 && <span aria-hidden className="mx-0.5 h-px w-3 bg-line-strong" />}
              <button type="button" data-testid="trail-item" data-path={s.path} data-line={s.start} aria-current={here ? "step" : undefined} title={`${s.path}${s.whole ? "" : `, ${lineLabel(s.start, s.end).toLowerCase()}`}`} onClick={() => goToStop(i)}
                className={cx("max-w-48 truncate rounded-md px-2 py-0.5", here ? "bg-marker-wash font-medium" : i > at ? "text-faint hover:text-text" : "text-muted hover:bg-hover hover:text-text")}>{s.name ?? baseName(s.path)}{!s.whole && (!s.name || s.name === stops[i - 1]?.name) && `:${s.start}`}</button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

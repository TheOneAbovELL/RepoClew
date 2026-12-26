"use client";
import { rich, say } from "@/lib/say";
import { useRef, useState } from "react";
import { LevelPicker } from "@/components/ui/basic";
import { CodeBlock, Inline } from "@/components/ui/code";
import { FileGlyph } from "@/components/ui/glyph";
import { cx } from "@/lib/cx";
import { Tether } from "./tether";
import { preview } from "@/lib/preview";
import { rowForLine } from "@/lib/selection";
import type { Level } from "@/lib/types";

/** The product in small: real source, real explanations, the same link between lines and rows. */
export function LandingPreview() {
  const [at, setAt] = useState(0), [line, setLine] = useState(15), [level, setLevel] = useState<Level>("beginner"), pair = useRef<HTMLDivElement>(null);
  const file = preview.files[at]!;
  const passage = file.passages.find((p) => line >= p.start && line <= p.end) ?? file.passages[0]!;
  const x = passage.levels[level], row = rowForLine(x.lines, line), marked = x.lines[row];
  const choose = (i: number) => { setAt(i); setLine(preview.files[i]!.passages[0]!.start + 1); };
  return (
    <figure data-testid="landing-preview" className="overflow-hidden rounded-2xl border border-line-strong/40 bg-panel shadow-pop">
      <div className="flex items-stretch overflow-x-auto border-b border-line [scrollbar-width:none]" role="group" aria-label={say("preview.sample-files")}>
        {preview.files.map((f, i) => <button key={f.path} type="button" aria-pressed={i === at} onClick={() => choose(i)} className={cx("flex shrink-0 items-center gap-2 border-r border-line px-4 py-3 font-mono text-xs outline-offset-[-3px] transition-colors", i === at ? "bg-bg shadow-[inset_0_2px_0_var(--marker)]" : "text-muted hover:text-text")}><FileGlyph path={f.path} />{f.path.split("/").at(-1)}</button>)}
      </div>
      <div ref={pair} className="relative grid grid-cols-1 lg:grid-cols-[minmax(0,1.25fr)_2.75rem_minmax(0,1fr)]">
        <div data-port className="h-[22rem] min-w-0 overflow-y-auto border-line bg-bg max-lg:border-b lg:h-[33rem] lg:border-r"><CodeBlock key={file.path} code={file.content} language={file.language} marked={marked ?? { start: line, end: line }} onLine={setLine} /></div>
        <div aria-hidden className="max-lg:hidden" />
        <div data-port className="flex h-[26rem] min-w-0 flex-col border-line bg-panel lg:h-[33rem] lg:border-l">
          <div className="border-b border-line p-3"><LevelPicker value={level} onChange={setLevel} testid="landing-preview-level" /></div>
          <div className="min-h-0 flex-1 overflow-y-auto pb-4" tabIndex={0} role="group" aria-label={say("preview.explanation")}>
            <div className="px-4 py-4"><p className="mb-1.5 font-mono text-sm font-semibold">{passage.name}</p><p className="text-[0.9375rem] leading-relaxed"><Inline text={x.simple} /></p></div>
            <ol className="border-t border-line pt-2">{x.lines.map((l, i) => <li key={i}><button type="button" aria-pressed={i === row} onClick={() => setLine(l.start)} className={cx("grid w-full grid-cols-[2.5rem_1fr] gap-2.5 py-1.25 pr-4 text-left text-[0.8125rem] leading-normal outline-offset-[-2px]", i === row ? "bg-marker-wash shadow-[inset_2px_0_0_var(--marker-text)]" : "hover:bg-hover")}><span className="pt-px text-right font-mono text-2xs text-faint">{l.start}</span><span style={{ paddingLeft: l.depth * 8 }}><Inline text={l.text} /></span></button></li>)}</ol>
            <div className="mt-3 border-t border-line px-4 pt-3"><p className="mb-1 text-xs text-muted">{say("preview.its-place-in-the-repository")}</p><p className="text-[0.8125rem]"><Inline text={x.role} /></p></div>
          </div>
        </div>
        <Tether box={pair} from={`[data-line="${(marked ?? { start: line }).start}"]`} to={'ol button[aria-pressed="true"]'} shape="across" redraw={`${file.path} ${line} ${level}`} />
      </div>
      <figcaption className="border-t border-line px-4 py-2.5 text-xs text-muted">{rich("preview.sample-project-files-this-text-was", preview.sample.name, preview.sample.files)}</figcaption>
    </figure>
  );
}

export function SampleAnswer() {
  const { content, citations } = preview.ask;
  return (
    <div className="mt-4 grid gap-2">
      {content.split("\n").filter(Boolean).map((l, i) => (
        <p key={i} className={cx(l.startsWith("- ") && "pl-4")}><Inline text={l.replace(/^- /, "")} cite={(id) => <span className="mx-0.5 rounded-sm border border-line-strong/40 bg-raised px-1 font-mono text-2xs text-muted" title={citations.find((c) => c.id === id)?.path}>{id.slice(1)}</span>} /></p>
      ))}
    </div>
  );
}
